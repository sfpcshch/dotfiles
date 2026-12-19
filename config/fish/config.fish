if test -f /usr/share/cachyos-fish-config/cachyos-config.fish
    source /usr/share/cachyos-fish-config/cachyos-config.fish
end

# Login PATH (start-umbriel runs `fish -l` and imports this into systemd)
fish_add_path -p "$HOME/.local/bin"

# Shell prompt and modern CLI tools (interactive only)
if status is-interactive
    starship init fish | source

    if type -q btop
        alias top="btop"
        alias htop="btop"
    end

    if type -q bat
        alias cat="bat --style=plain"
        alias bcat="bat"
    end

    if type -q micro
        set -gx EDITOR micro
        set -gx VISUAL micro
    end
end
