"""Exercise installer orchestration with an isolated home and explicit command stubs."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "AGENTS.md").is_file()
)


class ShellSandbox:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.home = root / "home"
        self.bin = root / "bin"
        self.home.mkdir()
        self.bin.mkdir()
        self.log = root / "commands"
        self.log.touch()
        # Never inherit the host PATH, credentials, shell hooks, or agent sockets.
        self.env = {
            "HOME": str(self.home),
            "PATH": str(self.bin),
            "SHELL": str(self.bin / "zsh"),
            "USER": "test",
            "COMMAND_LOG": str(self.log),
            "TMPDIR": str(root),
        }

    def allow(self, *commands: str) -> None:
        for command in commands:
            executable = shutil.which(command)
            assert executable, command
            (self.bin / command).symlink_to(executable)

    def stub(self, name: str, body: str = "exit 0") -> Path:
        script = self.bin / name
        script.write_text(
            '#!/bin/bash\nset -eu\nprintf "%s %s\\n" "${0##*/}" "$*" '
            '>> "$COMMAND_LOG"\n' + body + "\n"
        )
        script.chmod(0o755)
        return script

    def run(self, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "/bin/bash",
                "-c",
                'OSTYPE=darwin; script="$1"; shift; source "$script" "$@"',
                "test",
                str(script),
                *args,
            ],
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            # Fresh script startup on macOS exceeds ten seconds during isolated bootstrap tests.
            timeout=20,
        )


@pytest.fixture
def installer(tmp_path: Path) -> tuple[ShellSandbox, Path]:
    sandbox = ShellSandbox(tmp_path)
    sandbox.allow("dirname", "mkdir", "head", "grep", "cat")
    sandbox.stub("which", 'command -v "$1"')
    sandbox.stub("zsh")
    sandbox.stub("git")
    sandbox.stub(
        "brew",
        '[[ "${1:-}" == --version ]] && echo "Homebrew test"; '
        'if [[ "$*" == "list --formula uv" ]]; then command -v uv >/dev/null; exit; fi; '
        '[[ "$*" != "${FAIL_BREW_STEP:-}" ]]',
    )
    sandbox.stub("uv", '[[ "$*" != "${FAIL_STEP:-}" ]]')
    sandbox.stub("python3.14")
    sandbox.stub("curl", "exit 22")
    sandbox.stub("sh", "exit 1")
    repo = tmp_path / "repo"
    (repo / "scripts/macos").mkdir(parents=True)
    (repo / "scripts/lib").mkdir()
    (repo / "bin").mkdir()
    script = repo / "install.sh"
    shutil.copyfile(ROOT / "install.sh", script)
    shutil.copyfile(ROOT / "scripts/install.sh", repo / "scripts/install.sh")
    shutil.copyfile(ROOT / "scripts/lib/output.sh", repo / "scripts/lib/output.sh")
    shutil.copyfile(ROOT / "scripts/lib/host.sh", repo / "scripts/lib/host.sh")
    (repo / "config").mkdir()
    shutil.copyfile(ROOT / "config/links.tsv", repo / "config/links.tsv")
    (repo / "config/runtimes.conf").write_text(
        "NODE_VERSION=26\nPYTHON_VERSION=3.14\nPNPM_VERSION=12.15.0\n"
    )
    # Link mechanics have their own tests; this also blocks /opt/homebrew writes.
    (repo / "scripts/lib/links.sh").write_text(
        'safe_link() { printf "link %s %s\\n" "$1" "$2" >> "$COMMAND_LOG"; }\n'
    )
    for name in (
        "ssh.sh",
        "dock.sh",
        "file-associations.sh",
        "login-items.sh",
        "orbstack.sh",
    ):
        (repo / "scripts/macos" / name).symlink_to(sandbox.stub(name))
    (repo / "bin/dotfiles").symlink_to(sandbox.stub("dotfiles"))
    (sandbox.home / ".oh-my-zsh").mkdir()
    (sandbox.home / ".gitconfig.local").touch()
    workbench = sandbox.home / "code/public/workbench"
    (workbench / ".git").mkdir(parents=True)
    (workbench / "bin").mkdir()
    (workbench / "bin/workbench").symlink_to(sandbox.stub("workbench"))
    return sandbox, script


def test_installer_aborts_when_uv_bootstrap_fails(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    (sandbox.bin / "uv").unlink()
    sandbox.env["FAIL_BREW_STEP"] = "install uv"

    result = sandbox.run(script)

    assert result.returncode != 0
    assert "uv" in result.stdout
    assert "brew install uv" in sandbox.log.read_text()
    assert "Dotfiles setup complete" not in result.stdout
    assert "dock.sh" not in sandbox.log.read_text()


def test_installer_requires_uv_after_successful_bootstrap(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    (sandbox.bin / "uv").unlink()
    result = sandbox.run(script)

    assert result.returncode != 0
    assert "uv is unavailable" in result.stdout
    assert "Dotfiles setup complete" not in result.stdout


@pytest.mark.parametrize("failure", ["packages", "python"])
def test_required_install_failure_prevents_completion(
    installer: tuple[ShellSandbox, Path], failure: str
) -> None:
    sandbox, script = installer
    (sandbox.bin / "python3.14").unlink()
    sandbox.env["FAIL_STEP"] = (
        f"run --project {script.parent}/cli dotfiles brew install --profile personal"
        if failure == "packages"
        else "python install 3.14"
    )

    result = sandbox.run(script)

    assert result.returncode != 0
    assert "Dotfiles setup complete" not in result.stdout
    assert "Python 3.14 installed" not in result.stdout
    assert "workbench sync" not in sandbox.log.read_text()


def test_optional_pnpm_failure_warns_without_aborting(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    sandbox.stub("fnm", '[[ "$1" != env ]] || printf \'export FNM_DIR="%s/fnm"\\n\' "$HOME"')
    sandbox.stub("node")
    sandbox.stub("npx", "exit 1")

    result = sandbox.run(script)

    assert result.returncode == 0, result.stderr
    assert "pnpm could not be installed" in result.stdout
    assert "Dotfiles setup complete" in result.stdout


def test_installer_activates_existing_homebrew_outside_path(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    (sandbox.bin / "brew").unlink()
    prefix = sandbox.root / "homebrew"
    brew = prefix / "bin/brew"
    brew.parent.mkdir(parents=True)
    brew.write_text(
        "#!/bin/bash\n"
        "set -eu\n"
        'printf "%s %s\\n" "${0##*/}" "$*" >> "$COMMAND_LOG"\n'
        'if [[ "${1:-}" == shellenv ]]; then '
        'printf \'export PATH="%s/bin:$PATH"\\n\' "$HOMEBREW_PREFIX"; exit; fi\n'
        '[[ "${1:-}" == --version ]] && echo "Homebrew test"\n'
        'if [[ "$*" == "list --formula uv" ]]; then command -v uv >/dev/null; exit; fi\n'
    )
    brew.chmod(0o755)
    sandbox.env["HOMEBREW_PREFIX"] = str(prefix)
    sandbox.stub("fnm")
    sandbox.stub("tenv")

    result = sandbox.run(script, "--profile", "work")

    assert result.returncode == 0, result.stderr
    assert "Installing Homebrew" not in result.stdout
    assert "Homebrew already installed" in result.stdout
    assert "brew shellenv" in sandbox.log.read_text()


def test_work_installer_surfaces_terraform_download_failure(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    sandbox.stub("fnm")
    sandbox.stub(
        "tenv",
        'if [[ "$*" == "tf install latest" ]]; then '
        'echo "write tcp: socket is not connected" >&2; exit 1; fi',
    )

    result = sandbox.run(script, "--profile", "work")

    assert result.returncode == 1
    assert "write tcp: socket is not connected" in result.stderr
    assert "Terraform download failed" in result.stdout
    assert "workbench sync" not in sandbox.log.read_text()


def test_work_installer_skips_terraform_download_when_available(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    sandbox.stub("fnm")
    sandbox.stub("terraform")
    sandbox.stub("tenv", "exit 1")

    result = sandbox.run(script, "--profile", "work")

    assert result.returncode == 0, result.stderr
    assert "Terraform already installed" in result.stdout
    assert "tenv tf" not in sandbox.log.read_text()


def test_work_installer_runs_only_constrained_orchestration(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    sandbox.stub("fnm")
    sandbox.stub("tenv")

    result = sandbox.run(script, "--profile", "work")

    assert result.returncode == 0, result.stderr
    commands = sandbox.log.read_text()
    assert f"uv run --project {script.parent}/cli dotfiles brew install --profile work" in commands
    assert "fnm install 26" in commands
    assert "uv python install 3.14" in commands
    assert "tenv tf install latest" in commands
    assert "tenv tf use latest" in commands
    assert "workbench sync all --profile work" in commands
    assert "workbench drift all --profile work" in commands
    assert "orbstack.sh" in commands
    for forbidden in (
        "ssh.sh",
        "dock.sh",
        "file-associations.sh",
        "login-items.sh",
        "dotfiles clean",
        "get-pnpm",
        "workbench sync all\n",
    ):
        assert forbidden not in commands
    assert (sandbox.home / ".config/dotfiles/profile").read_text() == "work\n"


def test_work_installer_reattaches_detached_workbench(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    sandbox.stub("fnm")
    sandbox.stub("tenv")
    sandbox.stub(
        "git",
        '[[ "$*" == *"symbolic-ref --quiet HEAD"* ]] && exit 1; '
        '[[ "$*" == *"show-ref --verify --quiet refs/heads/main"* ]] && exit 0; '
        "exit 0",
    )

    result = sandbox.run(script, "--profile", "work")

    assert result.returncode == 0, result.stderr
    commands = sandbox.log.read_text()
    assert "git -C " in commands
    assert " checkout main" in commands
    assert "Reattaching Workbench to main" in result.stdout


@pytest.mark.parametrize("profile", ["personal", "work"])
def test_installer_links_inventory_for_selected_profile(
    installer: tuple[ShellSandbox, Path], profile: str
) -> None:
    sandbox, script = installer
    for tool in ("ghostty", "yazi", "zed", "tenv", "node", "npx"):
        sandbox.stub(tool)
    sandbox.stub("fnm", '[[ "$1" != env ]] || printf \'export FNM_DIR="%s/fnm"\\n\' "$HOME"')

    result = sandbox.run(script, "--profile", profile)

    assert result.returncode == 0, result.stderr
    commands = sandbox.log.read_text()
    for source in (
        "config/zsh/.zprofile",
        "config/zsh/.zshenv",
        "config/zsh/.zshrc",
        "config/zsh/amuse.zsh-theme",
        "config/ghostty/config",
    ):
        assert f"link {script.parent}/{source} " in commands
    for source in (
        "config/git/.gitconfig",
        "config/git/.gitignore_global",
        "config/yazi/yazi.toml",
        "config/zed/settings.json",
        "config/zed/keymap.json",
    ):
        assert (f"link {script.parent}/{source} " in commands) is (profile == "personal")


def test_rerun_uses_saved_work_profile(installer: tuple[ShellSandbox, Path]) -> None:
    sandbox, script = installer
    markers = sandbox.home / ".config/dotfiles"
    markers.mkdir(parents=True)
    (markers / "profile").write_text("work\n")
    sandbox.stub("fnm")
    sandbox.stub("tenv")

    result = sandbox.run(script)

    assert result.returncode == 0, result.stderr
    commands = sandbox.log.read_text()
    assert "dotfiles brew install --profile work" in commands
    assert "workbench sync all --profile work" in commands
    assert "config/git/.gitconfig" not in commands


def test_personal_install_replaces_stale_work_markers(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    markers = sandbox.home / ".config/dotfiles"
    markers.mkdir(parents=True)
    (markers / "profile").write_text("work\n")
    (markers / "root").write_text("/old/root\n")

    result = sandbox.run(script, "--profile", "personal")

    assert result.returncode == 0, result.stderr
    assert (markers / "profile").read_text() == "personal\n"
    assert (markers / "root").read_text() == f"{script.parent}\n"


def test_work_install_uses_configured_runtime_versions(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    sandbox.stub("fnm")
    sandbox.stub("tenv")
    (script.parent / "config/runtimes.conf").write_text(
        "NODE_VERSION=99\nPYTHON_VERSION=3.99\nPNPM_VERSION=99.1.0\n"
    )

    result = sandbox.run(script, "--profile", "work")

    assert result.returncode == 0, result.stderr
    commands = sandbox.log.read_text()
    assert "fnm install 99" in commands
    assert "uv python install 3.99" in commands
    assert "get-pnpm" not in commands


def test_installer_success_and_rerun_reconcile_required_steps(
    installer: tuple[ShellSandbox, Path],
) -> None:
    sandbox, script = installer
    for _ in range(2):
        result = sandbox.run(script)
        assert result.returncode == 0, result.stderr
        assert "Dotfiles setup complete" in result.stdout
    commands = sandbox.log.read_text()
    assert commands.count("dotfiles brew install") == 2
    assert commands.count("workbench sync all") == 2
    assert commands.count("workbench drift all") == 2


@pytest.mark.parametrize("retry_succeeds", [False, True])
def test_ssh_key_add_reports_the_retry_result(tmp_path: Path, retry_succeeds: bool) -> None:
    sandbox = ShellSandbox(tmp_path)
    sandbox.allow("dirname", "mkdir", "chmod", "cat", "grep", "awk")
    sandbox.stub("git", "echo test@example.invalid")
    sandbox.stub("pgrep")
    sandbox.stub("ssh-agent", "echo ':'")
    sandbox.stub("ssh-keygen", "echo '256 SHA256:test test@example.invalid'")
    sandbox.stub("ssh", "echo successfully authenticated")
    sandbox.stub(
        "ssh-add",
        '[[ "$1" != -l ]] || exit 1\n'
        'if [[ -f "$HOME/add-attempt" && "$RETRY_SUCCEEDS" == yes ]]; then exit 0; fi\n'
        ': > "$HOME/add-attempt"\nexit 1',
    )
    sandbox.env["RETRY_SUCCEEDS"] = "yes" if retry_succeeds else "no"
    (sandbox.home / ".gitconfig.local").touch()
    ssh_dir = sandbox.home / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "id_ed25519").touch()
    (ssh_dir / "id_ed25519.pub").touch()

    result = sandbox.run(ROOT / "scripts/macos/ssh.sh")

    assert result.returncode == 0, result.stderr
    assert ("SSH key added to ssh-agent" in result.stdout) is retry_succeeds
    assert ("Could not add key to ssh-agent" in result.stdout) is not retry_succeeds
    assert sandbox.log.read_text().count("ssh-add --apple-use-keychain") == 2


_OMLX_REVISION = "1eb06ea4deb54f888e9b32d5680a4516db8401f4"


@pytest.fixture
def omlx(tmp_path: Path) -> ShellSandbox:
    sandbox = ShellSandbox(tmp_path)
    sandbox.allow("dirname", "mkdir", "mktemp", "rm", "cp", "jq", "cmp", "install", "touch")
    prefix = tmp_path / "omlx"
    (prefix / "libexec/bin").mkdir(parents=True)
    (prefix / "libexec/bin/python").symlink_to(
        sandbox.stub("python", 'exit "${GRAMMAR_STATUS:-0}"')
    )
    (prefix / "libexec/bin/hf").symlink_to(sandbox.stub("hf"))
    sandbox.env["OMLX_PREFIX"] = str(prefix)
    sandbox.stub(
        "brew",
        'case "$*" in\n'
        '  "--prefix omlx") echo "$OMLX_PREFIX";;\n'
        '  "services restart jundot/omlx/omlx")\n'
        '    [[ "${RESTART_FAILS:-no}" == no ]] || exit 1\n'
        '    echo healthy > "$HOME/service-state";;\n'
        '  "reinstall jundot/omlx/omlx --with-grammar") exit 1;;\n'
        "  *) exit 99;;\nesac",
    )
    sandbox.stub(
        "curl",
        '[[ "$*" == *http://127.0.0.1:8000/health* ]] || exit 99\n'
        '[[ "${HEALTH_FAILS:-no}" == no && "$(< "$HOME/service-state")" == healthy ]] || exit 7\n'
        'if [[ -n "${HEALTH_BODY+x}" ]]; then printf "%s" "$HEALTH_BODY"; '
        'else echo \'{"status":"healthy","engine_pool":{"model_count":1}}\'; fi',
    )
    (sandbox.home / "service-state").write_text("healthy\n")
    model = sandbox.home / ".omlx/models/mlx-community/Qwen4-35B-A3B-3bit"
    model.mkdir(parents=True)
    (model / "model.safetensors.index.json").write_text("{}")
    for shard in range(1, 6):
        (model / f"model-{shard:05}-of-00005.safetensors").write_text("weights")
    (model / ".dotfiles-revision").write_text(f"{_OMLX_REVISION}\n")
    return sandbox


def test_omlx_restarts_an_unchanged_but_stopped_service(omlx: ShellSandbox) -> None:
    script = ROOT / "scripts/macos/omlx.sh"
    assert omlx.run(script).returncode == 0
    omlx.log.write_text("")
    (omlx.home / "service-state").write_text("stopped\n")

    result = omlx.run(script)

    assert result.returncode == 0, result.stderr
    assert "services restart" in omlx.log.read_text()
    assert "oMLX ready" in result.stdout


def test_omlx_retries_failed_restart_even_with_old_service_healthy(
    omlx: ShellSandbox,
) -> None:
    script = ROOT / "scripts/macos/omlx.sh"
    omlx.env["RESTART_FAILS"] = "yes"

    failed = omlx.run(script)

    assert failed.returncode != 0
    assert "oMLX ready" not in failed.stdout
    omlx.env["RESTART_FAILS"] = "no"
    omlx.log.write_text("")

    recovered = omlx.run(script)

    assert recovered.returncode == 0, recovered.stderr
    assert "services restart" in omlx.log.read_text()
    assert "oMLX ready" in recovered.stdout


@pytest.mark.parametrize("empty", [False, True])
def test_omlx_rejects_incomplete_weights_after_download(omlx: ShellSandbox, empty: bool) -> None:
    shard = next((omlx.home / ".omlx/models").rglob("model-00001-*.safetensors"))
    if empty:
        shard.write_text("")
    else:
        shard.unlink()

    result = omlx.run(ROOT / "scripts/macos/omlx.sh")

    assert result.returncode != 0
    assert "oMLX ready" not in result.stdout
    assert "hf download" in omlx.log.read_text()
    assert "services restart" not in omlx.log.read_text()


def test_omlx_healthy_rerun_preserves_settings_without_restart(
    omlx: ShellSandbox,
) -> None:
    settings = omlx.home / ".omlx/settings.json"
    settings.write_text('{"auth": {"api_key": "test-value"}, "future": {"enabled": true}}')
    script = ROOT / "scripts/macos/omlx.sh"
    first = omlx.run(script)
    assert first.returncode == 0, first.stderr
    stat = settings.stat()
    omlx.log.write_text("")

    result = omlx.run(script)

    assert result.returncode == 0, result.stderr
    assert "services restart" not in omlx.log.read_text()
    assert "hf download" not in omlx.log.read_text()
    assert "curl" in omlx.log.read_text()
    assert settings.stat().st_mtime_ns == stat.st_mtime_ns
    assert stat.st_mode & 0o777 == 0o600
    merged = json.loads(settings.read_text())
    assert merged["auth"] == {"api_key": "test-value"}
    assert merged["future"] == {"enabled": True}
    assert merged["model"]["model_dir"] == str(omlx.home / ".omlx/models")
    assert not (omlx.home / ".omlx/.restart-required").exists()


def test_omlx_health_failure_does_not_claim_readiness_and_retries(
    omlx: ShellSandbox,
) -> None:
    script = ROOT / "scripts/macos/omlx.sh"
    omlx.env["HEALTH_FAILS"] = "yes"

    failed = omlx.run(script)

    assert failed.returncode != 0
    assert "did not become healthy" in failed.stderr
    assert "oMLX ready" not in failed.stdout
    omlx.env["HEALTH_FAILS"] = "no"
    omlx.log.write_text("")
    recovered = omlx.run(script)
    assert recovered.returncode == 0, recovered.stderr
    assert "services restart" in omlx.log.read_text()


@pytest.mark.parametrize("contents", ["{broken", "[]", "null"])
def test_omlx_invalid_settings_are_preserved_and_abort(omlx: ShellSandbox, contents: str) -> None:
    settings = omlx.home / ".omlx/settings.json"
    settings.write_text(contents)

    result = omlx.run(ROOT / "scripts/macos/omlx.sh")

    assert result.returncode != 0
    assert settings.read_text() == contents
    assert "oMLX ready" not in result.stdout
    assert "services restart" not in omlx.log.read_text()


def test_omlx_grammar_install_failure_prevents_readiness(omlx: ShellSandbox) -> None:
    omlx.env["GRAMMAR_STATUS"] = "1"

    result = omlx.run(ROOT / "scripts/macos/omlx.sh")

    assert result.returncode != 0
    assert "brew reinstall" in omlx.log.read_text()
    assert "services restart" not in omlx.log.read_text()
    assert "oMLX ready" not in result.stdout


def test_omlx_download_repairs_partial_model_before_restart(omlx: ShellSandbox) -> None:
    shard = next((omlx.home / ".omlx/models").rglob("model-00001-*.safetensors"))
    shard.unlink()
    omlx.stub("hf", 'printf weights > "$6/model-00001-of-00005.safetensors"')

    result = omlx.run(ROOT / "scripts/macos/omlx.sh")

    assert result.returncode == 0, result.stderr
    assert shard.read_text() == "weights"
    commands = omlx.log.read_text()
    assert f"hf download mlx-community/Qwen4-35B-A3B-3bit --revision {_OMLX_REVISION}" in commands
    assert "--exclude *.py" in commands
    assert commands.index("hf download") < commands.index("services restart")
    assert "oMLX ready" in result.stdout


def test_omlx_complete_unpinned_model_is_reconciled_to_revision(
    omlx: ShellSandbox,
) -> None:
    revision = next((omlx.home / ".omlx/models").rglob(".dotfiles-revision"))
    revision.unlink()

    result = omlx.run(ROOT / "scripts/macos/omlx.sh")

    assert result.returncode == 0, result.stderr
    assert revision.read_text() == f"{_OMLX_REVISION}\n"
    assert f"--revision {_OMLX_REVISION}" in omlx.log.read_text()


def test_omlx_loader_repair_preserves_existing_record_entries() -> None:
    script = (ROOT / "scripts/macos/omlx.sh").read_text()

    assert "printf 'xgrammar/libxgrammar_bindings.dylib,,\\n' >> \"$record\"" in script
    assert "printf 'xgrammar/libxgrammar_bindings.dylib,,\\n' > \"$record\"" not in script


@pytest.mark.parametrize(
    "body",
    [
        "",
        "<html>ok</html>",
        "{}",
        '{"status":"healthy"}',
        '{"status":"healthy","engine_pool":{"model_count":0}}',
        '{"status":"loading","engine_pool":{"model_count":1}}',
    ],
)
def test_omlx_rejects_unrelated_health_responses(omlx: ShellSandbox, body: str) -> None:
    omlx.env["HEALTH_BODY"] = body

    result = omlx.run(ROOT / "scripts/macos/omlx.sh")

    assert result.returncode != 0
    assert "oMLX ready" not in result.stdout
