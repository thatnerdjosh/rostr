# Bash completion for rostr command
# Source this file in ~/.bashrc:
#   source ~/.rostr/completions/rostr.bash
# or install to:
#   /etc/bash_completion.d/rostr

_rostr_completions() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local prev="${COMP_WORDS[COMP_CWORD-1]}"
    local commands="list add remove edit info ssh search sync validate backup groups stats purge move audit-os uptime-sync init doctor update export"

    # First argument - complete commands
    if [[ ${COMP_CWORD} == 1 ]]; then
        COMPREPLY=($(compgen -W "$commands" -- "$cur"))
        return
    fi

    # Command-specific completions
    case "${COMP_WORDS[1]}" in
        ssh|info|remove|purge|edit)
            # Complete with hostnames
            local hostnames=$(rostr list -q 2>/dev/null)
            COMPREPLY=($(compgen -W "$hostnames" -- "$cur"))
            ;;
        move)
            if [[ ${COMP_CWORD} == 2 ]]; then
                # First arg: hostname
                local hostnames=$(rostr list -q 2>/dev/null)
                COMPREPLY=($(compgen -W "$hostnames" -- "$cur"))
            elif [[ ${COMP_CWORD} == 3 ]]; then
                # Second arg: group
                local groups=$(ls ~/.rostr/inventory/groups/*.yaml 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//')
                COMPREPLY=($(compgen -W "$groups" -- "$cur"))
            fi
            ;;
        list)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "-g --group --tag --json --csv -q --quiet --all --dry-run" -- "$cur"))
            elif [[ "$prev" == "-g" || "$prev" == "--group" ]]; then
                local groups=$(ls ~/.rostr/inventory/groups/*.yaml 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//')
                COMPREPLY=($(compgen -W "$groups" -- "$cur"))
            fi
            ;;
        add)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "--csv --hostname -i --ip -g --group -o --os -t --tags -n --notes --dry-run" -- "$cur"))
            elif [[ "$prev" == "--csv" ]]; then
                COMPREPLY=($(compgen -f -- "$cur"))
            elif [[ "$prev" == "-g" || "$prev" == "--group" ]]; then
                local groups=$(ls ~/.rostr/inventory/groups/*.yaml 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//')
                COMPREPLY=($(compgen -W "$groups" -- "$cur"))
            fi
            ;;
        audit-os)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "-g --group --fix -y --yes -q --quiet --workers --timeout --dry-run" -- "$cur"))
            elif [[ "$prev" == "-g" || "$prev" == "--group" ]]; then
                local groups=$(ls ~/.rostr/inventory/groups/*.yaml 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//')
                COMPREPLY=($(compgen -W "$groups" -- "$cur"))
            fi
            ;;
        uptime-sync)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "--full --dry-run" -- "$cur"))
            fi
            ;;
        export)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "--format -o --output --anonymize --dry-run" -- "$cur"))
            elif [[ "$prev" == "--format" ]]; then
                COMPREPLY=($(compgen -W "yaml json csv" -- "$cur"))
            elif [[ "$prev" == "-o" || "$prev" == "--output" ]]; then
                COMPREPLY=($(compgen -f -- "$cur"))
            fi
            ;;
        sync|backup|validate|groups|stats|init|doctor|update)
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "--dry-run" -- "$cur"))
            fi
            ;;
    esac
}

complete -F _rostr_completions rostr
