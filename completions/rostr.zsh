#compdef rostr
# Zsh completion for rostr command
# Add to fpath and source, or add to ~/.zshrc:
#   source ~/.rostr/completions/rostr.zsh

_rostr() {
    local -a commands
    commands=(
        'list:List all servers'
        'add:Add a new server'
        'remove:Mark a server as inactive'
        'purge:Permanently delete a server'
        'edit:Open server entry in editor'
        'info:Show server details'
        'ssh:SSH to a server'
        'search:Search servers'
        'sync:Regenerate all config files'
        'validate:Check for issues'
        'backup:Create timestamped backup'
        'groups:List all groups'
        'stats:Show statistics'
        'move:Move server to different group'
        'audit-os:Audit OS versions via SSH'
        'uptime-sync:Sync inventory to Uptime Kuma'
        'init:Initialize rostr'
        'doctor:Run diagnostics'
        'update:Update rostr from git'
        'export:Export inventory'
    )

    _arguments -C \
        '--dry-run[Show what would be done without making changes]' \
        '--version[Show version]' \
        '--help[Show help]' \
        '1: :->command' \
        '*: :->args'

    case $state in
        command)
            _describe -t commands 'rostr commands' commands
            ;;
        args)
            case $words[2] in
                ssh|info|remove|purge|edit)
                    local -a hostnames
                    hostnames=(${(f)"$(rostr list -q 2>/dev/null)"})
                    _describe -t hostnames 'hostnames' hostnames
                    ;;
                move)
                    if [[ $CURRENT == 3 ]]; then
                        local -a hostnames
                        hostnames=(${(f)"$(rostr list -q 2>/dev/null)"})
                        _describe -t hostnames 'hostnames' hostnames
                    elif [[ $CURRENT == 4 ]]; then
                        local -a groups
                        groups=(${(f)"$(ls ~/.rostr/inventory/groups/*.yaml 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//')"})
                        _describe -t groups 'groups' groups
                    fi
                    ;;
                list)
                    _arguments \
                        '--dry-run[Show what would be done]' \
                        '-g[Filter by group]:group:' \
                        '--group[Filter by group]:group:' \
                        '--tag[Filter by tag]:tag:' \
                        '--json[Output as JSON]' \
                        '--csv[Output as CSV]' \
                        '-q[Quiet mode]' \
                        '--quiet[Quiet mode]' \
                        '--all[Include inactive servers]'
                    ;;
                add)
                    _arguments \
                        '--dry-run[Show what would be done]' \
                        '--csv[Import from CSV file]:file:_files' \
                        '--hostname[Server hostname]:hostname:' \
                        '-i[Server IP address]:ip:' \
                        '--ip[Server IP address]:ip:' \
                        '-g[Server group]:group:' \
                        '--group[Server group]:group:' \
                        '-o[Operating system]:os:' \
                        '--os[Operating system]:os:' \
                        '-t[Tags (comma-separated)]:tags:' \
                        '--tags[Tags (comma-separated)]:tags:' \
                        '-n[Notes]:notes:' \
                        '--notes[Notes]:notes:'
                    ;;
                audit-os)
                    _arguments \
                        '--dry-run[Show what would be done]' \
                        '-g[Audit only servers in this group]:group:' \
                        '--group[Audit only servers in this group]:group:' \
                        '--fix[Auto-update inventory with actual OS]' \
                        '-y[Skip confirmation prompt]' \
                        '--yes[Skip confirmation prompt]' \
                        '-q[Only show mismatches]' \
                        '--quiet[Only show mismatches]' \
                        '--workers[Number of parallel SSH connections]:workers:' \
                        '--timeout[SSH timeout in seconds]:timeout:'
                    ;;
                uptime-sync)
                    _arguments \
                        '--dry-run[Show what would be done]' \
                        '--full[Full sync including orphan removal]'
                    ;;
                export)
                    _arguments \
                        '--dry-run[Show what would be done]' \
                        '--format[Export format]:format:(yaml json csv)' \
                        '-o[Output file]:file:_files' \
                        '--output[Output file]:file:_files' \
                        '--anonymize[Anonymize IP addresses]'
                    ;;
                sync|backup|validate|groups|stats|init|doctor|update)
                    _arguments \
                        '--dry-run[Show what would be done]'
                    ;;
            esac
            ;;
    esac
}

compdef _rostr rostr
