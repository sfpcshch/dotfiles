source /usr/share/cachyos-fish-config/cachyos-config.fish

# overwrite greeting
# potentially disabling fastfetch
#function fish_greeting
#    # smth smth
#end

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

    if type -q fzf
        fzf --fish | source
        if test -f "$HOME/.config/fzf/themes/noctalia.sh"
            set -l _fzf_colors (string match -ar -- '--color=[^"[:space:]]+' < "$HOME/.config/fzf/themes/noctalia.sh")
            if test (count $_fzf_colors) -gt 0
                set -gx FZF_DEFAULT_OPTS (string join -- ' ' $_fzf_colors)
            end
        end
    end
end
