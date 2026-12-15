#!/bin/bash
set -euo pipefail

# Source shared print functions
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
source "$SCRIPT_DIR/../lib/output.sh"

print_header "🔐 SSH Setup"
# Pull email from git identity (set during install.sh) or prompt
if [[ -f "$HOME/.gitconfig.local" ]]; then
    EMAIL=$(git config --file "$HOME/.gitconfig.local" user.email 2>/dev/null || echo "")
fi
if [[ -z "${EMAIL:-}" ]]; then
    printf "  Enter email for SSH key: "
    read -r EMAIL
    if [[ -z "$EMAIL" ]]; then
        print_warn "Email required for SSH key generation"
        exit 1
    fi
fi
SSH_KEY="$HOME/.ssh/id_ed25519"
SSH_CONFIG="$HOME/.ssh/config"

# Create .ssh directory if it doesn't exist
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"

# Check if SSH key already exists
print_section "SSH Key"
if [ -f "$SSH_KEY" ]; then
    print_info "SSH key already exists at $SSH_KEY"
else
    print_action "Generating new SSH key..."
    ssh-keygen -t ed25519 -C "$EMAIL" -f "$SSH_KEY" -N "" >/dev/null 2>&1
    print_success "SSH key generated"
fi

# Ensure both private and public keys exist
if [ ! -f "${SSH_KEY}.pub" ]; then
    print_warn "Public key not found. Something went wrong with key generation."
    exit 1
fi

# Start ssh-agent only if not already running
if ! pgrep -u "$USER" ssh-agent >/dev/null; then
    eval "$(ssh-agent -s)" >/dev/null 2>&1
fi

# Create/update SSH config, preserving any existing custom configuration
print_section "SSH Config"
if [ ! -f "$SSH_CONFIG" ]; then
    print_action "Creating SSH config..."
    cat > "$SSH_CONFIG" <<EOL
Host github.com
    UseKeychain yes
    AddKeysToAgent yes
    IdentityFile ~/.ssh/id_ed25519
EOL
else
    # Check if our configuration is already present
    if ! grep -q "IdentityFile ~/.ssh/id_ed25519" "$SSH_CONFIG"; then
        echo "Updating SSH config..."
        # Timestamped backup so a rerun never overwrites the previous backup.
        cp "$SSH_CONFIG" "${SSH_CONFIG}.backup.$(date +%Y%m%d%H%M%S)"
        cat >> "$SSH_CONFIG" <<EOL

# Added by setup script
Host *
    UseKeychain yes
    AddKeysToAgent yes
    IdentityFile ~/.ssh/id_ed25519
EOL
    else
        print_info "SSH config already contains our settings"
    fi
fi
chmod 600 "$SSH_CONFIG"

# Add key to ssh-agent only if not already added (idempotent)
print_section "SSH Agent"
if ssh-add -l 2>/dev/null | grep "$SSH_KEY" >/dev/null || ssh-add -l 2>/dev/null | grep "$(ssh-keygen -lf "$SSH_KEY" 2>/dev/null | awk '{print $2}')" >/dev/null; then
    print_info "SSH key already in ssh-agent"
else
    print_action "Adding SSH key to ssh-agent..."
    if ssh-add --apple-use-keychain "$SSH_KEY" 2>/dev/null || {
        eval "$(ssh-agent -s)" >/dev/null 2>&1
        ssh-add --apple-use-keychain "$SSH_KEY" 2>/dev/null
    }; then
        print_success "SSH key added to ssh-agent"
    else
        print_warn "Could not add key to ssh-agent"
    fi
fi

# Test GitHub SSH connection — skip manual steps if already working
print_section "GitHub Connection"
ssh_output=$(ssh -T git@github.com 2>&1 || true)
if echo "$ssh_output" | grep "successfully authenticated" >/dev/null; then
    print_success "GitHub SSH connection healthy"
else
    # Not connected — copy key and show setup instructions
    pbcopy < "${SSH_KEY}.pub"
    print_warn "GitHub SSH not connected yet"
    print_info "Public key copied to clipboard"
    printf "\n"
    printf "  ${BOLD}Add your SSH key to GitHub:${NC}\n"
    printf "  1. Go to ${CYAN}https://github.com/settings/keys${NC}\n"
    printf "  2. Click 'New SSH key' and paste (already in clipboard)\n"
    printf "\n"
    printf "  ${DIM}Press Enter after adding the key to continue, or Ctrl+C to skip...${NC}"
    read -r
    ssh_verify=$(ssh -T git@github.com 2>&1 || true)
    if echo "$ssh_verify" | grep "successfully authenticated" >/dev/null; then
        print_success "GitHub SSH connection verified"
    else
        print_warn "Still not connected — verify manually: ssh -T git@github.com"
    fi
fi
