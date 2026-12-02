source /usr/share/cachyos-fish-config/cachyos-config.fish

# overwrite greeting
# potentially disabling fastfetch
#function fish_greeting
#    # smth smth
#end

# Login PATH & Development Environment (start-umbriel runs `fish -l` and imports this into systemd)
fish_add_path -p "$HOME/.local/bin"
if not set -q JAVA_HOME
    set -gx JAVA_HOME $HOME/.local/share/java/jdk-17.0.20.1+1
end
if not set -q ANDROID_HOME
    set -gx ANDROID_HOME $HOME/Android/Sdk
end
if not set -q ANDROID_SDK_ROOT
    set -gx ANDROID_SDK_ROOT $HOME/Android/Sdk
end
test -d "$JAVA_HOME/bin" && fish_add_path -a $JAVA_HOME/bin
test -d "$ANDROID_HOME/platform-tools" && fish_add_path -a $ANDROID_HOME/platform-tools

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

    # Lightweight Docker / CVAT lab helpers (on-demand instead of keeping 18 containers idle)
    if type -q docker
        if test -f "$HOME/cvat/docker-compose.yml"
            function cvat-up --description "Start CVAT labeling stack"
                docker compose -f "$HOME/cvat/docker-compose.yml" up -d
            end

            function cvat-down --description "Stop CVAT labeling stack"
                docker compose -f "$HOME/cvat/docker-compose.yml" stop
            end
        end

        function docker-stop-all --description "Stop all running Docker containers"
            set -l ids (docker ps -q)
            if test -n "$ids"
                docker stop $ids
            end
        end
    end

    if type -q lazydocker
        alias lzd="lazydocker"
    end
end
