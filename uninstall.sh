#!/bin/bash

set -euo pipefail  # Enable strict error handling

# Define the timestamp for backup and log filenames
readonly TIMESTAMP=$(date +"%Y%m%d%H%M%S")
readonly LOGFILE="/var/log/lxc_uninstall_${TIMESTAMP}.log"

# Define directories and files
# Outside the directories this script removes.
readonly BACKUP_DIR="/var/backups/lxc_autoscale"
readonly CONFIG_FILE="/etc/lxc_autoscale/lxc_autoscale.yaml"
readonly INSTALL_DIRS=(
    "/usr/local/bin/lxc_autoscale"
    "/etc/lxc_autoscale"
    "/var/lib/lxc_autoscale"
)
readonly LOG_FILES=(
    "/var/log/lxc_autoscale.log"
    "/var/log/lxc_autoscale.json"
)

# Define text styles and emojis using printf for better portability
readonly BOLD=$(tput bold 2>/dev/null || printf '')
readonly RESET=$(tput sgr0 2>/dev/null || printf '')
readonly GREEN=$(tput setaf 2 2>/dev/null || printf '')
readonly RED=$(tput setaf 1 2>/dev/null || printf '')
readonly YELLOW=$(tput setaf 3 2>/dev/null || printf '')
readonly CHECKMARK=$'\xe2\x9c\x85'
readonly CROSSMARK=$'\xe2\x9d\x8c'
readonly THANKS=$'\xf0\x9f\x99\x8f'
readonly URL=$'\xf0\x9f\x94\x97'

# Trap errors and cleanup
cleanup() {
    local exit_code=$?
    if [ $exit_code -ne 0 ]; then
        log "ERROR" "Script failed with exit code: $exit_code"
        log "ERROR" "Check $LOGFILE for details"
    fi
    exit $exit_code
}
trap cleanup EXIT

# Enhanced logging function with severity levels
log() {
    local level="$1"
    local message="$2"
    local timestamp
    timestamp=$(date +"%Y-%m-%d %H:%M:%S")
    
    case $level in
        "INFO")
            printf "%s [%s%s%s] %s\n" "$timestamp" "${GREEN}" "$level" "${RESET}" "$message" | tee -a "$LOGFILE"
            ;;
        "WARN")
            printf "%s [%s%s%s] %s\n" "$timestamp" "${YELLOW}" "$level" "${RESET}" "$message" | tee -a "$LOGFILE"
            ;;
        "ERROR")
            printf "%s [%s%s%s] %s\n" "$timestamp" "${RED}" "$level" "${RESET}" "$message" | tee -a "$LOGFILE"
            ;;
    esac
}

# Check if running as root
check_root() {
    if [ "$(id -u)" -ne 0 ]; then
        log "ERROR" "This script must be run as root"
        exit 1
    fi
}

# Backup configuration
backup_config() {
    if [ ! -f "$CONFIG_FILE" ]; then
        log "WARN" "Configuration file not found at $CONFIG_FILE"
        return 0
    fi

    mkdir -p "$BACKUP_DIR" || {
        log "ERROR" "Failed to create backup directory at $BACKUP_DIR"
        return 1
    }

    local backup_file="${BACKUP_DIR}/lxc_autoscale_backup_${TIMESTAMP}.yaml"
    if cp "$CONFIG_FILE" "$backup_file"; then
        log "INFO" "${CHECKMARK} Configuration backed up to $backup_file"
        return 0
    else
        log "ERROR" "${CROSSMARK} Failed to backup configuration"
        return 1
    fi
}

# Stop services and processes
stop_services() {
    # Stop and disable the service first: systemd would restart a killed daemon.
    # A service that is stopped but enabled has to be disabled too.
    if systemctl disable --now lxc_autoscale.service >/dev/null 2>&1; then
        log "INFO" "${CHECKMARK} Stopped and disabled service"
    else
        log "INFO" "Service not found or already disabled"
    fi

    # Kill what is left of the daemon. Match its script path: "lxc_autoscale"
    # alone also matches an editor open on the configuration file.
    if pgrep -f "/usr/local/bin/lxc_autoscale/lxc_autoscale.py" >/dev/null; then
        pkill -9 -f "/usr/local/bin/lxc_autoscale/lxc_autoscale.py" && \
            log "INFO" "${CHECKMARK} Killed LXC AutoScale processes" || \
            log "ERROR" "${CROSSMARK} Failed to kill processes"
    else
        log "INFO" "No running LXC AutoScale processes found"
    fi
}

# Remove installation files
remove_files() {
    # Remove service file
    rm -f /etc/systemd/system/lxc_autoscale.service && \
        log "INFO" "${CHECKMARK} Removed service file" || \
        log "WARN" "Service file not found or couldn't be removed"

    # Remove installation directories
    for dir in "${INSTALL_DIRS[@]}"; do
        if [ -d "$dir" ]; then
            rm -rf "$dir" && \
                log "INFO" "${CHECKMARK} Removed $dir" || \
                log "ERROR" "${CROSSMARK} Failed to remove $dir"
        else
            log "INFO" "Directory $dir not found"
        fi
    done

    # Remove log files
    for log_file in "${LOG_FILES[@]}"; do
        if [ -f "$log_file" ]; then
            rm -f "$log_file" && \
                log "INFO" "${CHECKMARK} Removed $log_file" || \
                log "ERROR" "${CROSSMARK} Failed to remove $log_file"
        fi
    done
}

# Main execution
main() {
    check_root
    log "INFO" "Starting LXC AutoScale uninstallation..."
    
    backup_config
    stop_services
    remove_files
    systemctl daemon-reload  # Reload systemd after service removal

    log "INFO" "LXC AutoScale uninstallation complete!"
    log "INFO" "${THANKS} ${BOLD}Thank you for using LXC AutoScale!${RESET}"
    log "INFO" "${URL} ${BOLD}Repository: https://github.com/fabriziosalmi/proxmox-lxc-autoscale${RESET}"
}

main "$@"
