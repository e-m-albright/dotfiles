"""The real packages.toml must satisfy the manifest model's invariants.

Loading through PackageManifest exercises TOML well-formedness and the
tombstone rule (disabled entries carry a dated reason), so a malformed edit
fails `just check` instead of surfacing on the next `dotfiles brew install`.
"""

from pathlib import Path

from dotfiles.features.packages.manifest import ALL_FLAGS, PackageManifest, enabled_packages

MANIFEST = (
    next(
        parent
        for parent in Path(__file__).resolve().parents
        if (parent / "AGENTS.md").is_file()
    )
    / "config/packages.toml"
)


def test_packages_toml_loads_through_model() -> None:
    manifest = PackageManifest.load(MANIFEST)
    assert manifest.sections, "packages.toml parsed to zero sections"


def test_node_is_enabled_and_bun_and_deno_are_retired() -> None:
    manifest = PackageManifest.load(MANIFEST)
    packages = {
        package.name: package
        for section in manifest.sections
        for package in section.packages
    }
    assert not packages["fnm"].disabled
    assert packages["bun"].disabled
    assert "oven-sh/bun" not in manifest.taps.items
    assert packages["deno"].disabled


def test_pi_is_an_enabled_pinned_ai_package() -> None:
    manifest = PackageManifest.load(MANIFEST)
    pi = next(
        package
        for package in manifest.npm_packages
        if package.name == "@earendil-works/pi-coding-agent"
    )
    assert not pi.disabled
    assert pi.flag == "ai"
    assert pi.version == "1.6.1"


def test_agent_apps_keep_gemini_desktop_and_antigravity_cli() -> None:
    manifest = PackageManifest.load(MANIFEST)
    packages = {
        package.name: package
        for section in manifest.sections
        for package in section.packages
    }
    assert not packages["antigravity-cli"].disabled
    assert "agy" in packages["antigravity-cli"].note
    assert packages["antigravity-ide"].disabled
    assert packages["cmux"].disabled
    assert packages["paseo"].disabled
    assert packages["gemini-cli"].disabled
    assert packages["herdr-app"].disabled
    assert packages["antigravity"].disabled
    gemini = ("google-gemini", "cask")
    assert gemini in enabled_packages(manifest, flags_on=ALL_FLAGS, profile="personal")
    assert gemini not in enabled_packages(manifest, flags_on=ALL_FLAGS - {"ai"})
    assert gemini not in enabled_packages(manifest, flags_on=ALL_FLAGS, profile="work")


def test_work_profile_is_the_exact_approved_allowlist() -> None:
    work = PackageManifest.load(MANIFEST).profiles["work"]
    assert work.formulae == [
        "git",
        "git-lfs",
        "git-delta",
        "gh",
        "jq",
        "yq",
        "ripgrep",
        "fd",
        "fzf",
        "bat",
        "zoxide",
        "just",
        "shellcheck",
        "lefthook",
        "gitleaks",
        "fnm",
        "uv",
        "awscli",
        "tenv",
    ]
    assert work.casks == [
        "rectangle",
        "flycut",
        "ghostty",
        "caffeine",
        "flux-app",
        "typewhisper",
        "zed",
        "spotify",
        "claude-code",
        "orbstack",
        "microsoft-365-copilot",
    ]
    assert work.taps == []
    assert work.npm_packages == ["@earendil-works/pi-coding-agent"]


def test_microsoft_365_copilot_is_work_only() -> None:
    manifest = PackageManifest.load(MANIFEST)
    copilot = ("microsoft-365-copilot", "cask")
    assert copilot in enabled_packages(manifest, flags_on=ALL_FLAGS, profile="work")
    assert copilot not in enabled_packages(manifest, flags_on=ALL_FLAGS, profile="personal")


def test_disabled_entries_carry_dated_reasons() -> None:
    manifest = PackageManifest.load(MANIFEST)
    # The model validators enforce this on load; assert on real data anyway so
    # the invariant's coverage is visible, not incidental.
    for section in manifest.sections:
        for package in section.packages:
            if package.disabled:
                assert package.reason.strip(), package.name


def test_granola_is_retired() -> None:
    manifest = PackageManifest.load(MANIFEST)
    granola = next(
        package
        for section in manifest.sections
        for package in section.packages
        if package.name == "granola"
    )
    assert granola.disabled
    assert "retired" in granola.reason.lower()


def test_lima_is_retired() -> None:
    manifest = PackageManifest.load(MANIFEST)
    lima = next(
        package
        for section in manifest.sections
        for package in section.packages
        if package.name == "lima"
    )
    assert lima.disabled
    assert "native" in lima.reason.lower()
