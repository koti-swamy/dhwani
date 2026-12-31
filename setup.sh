#!/usr/bin/env bash
# Sets up and starts Dhwani with Docker on Ubuntu, also inside WSL. Run it again at any time.
#   bash setup.sh            asks before it installs anything or uses the graphics card
#   bash setup.sh --gpu      uses the NVIDIA graphics card
#   bash setup.sh --no-gpu   doesn't
#   bash setup.sh --answers "gpu=no phone=yes" --music /mnt/d/Music
#                            asks nothing, for coding agents: see docs/agent-setup.md
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

GPU_FILES="docker-compose.yml,docker-compose.gpu.yml"
want_gpu=ask
gpu_flag=
usage() { sed -n '2,7s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit "$1"; }
while [ $# -gt 0 ]; do
    case "$1" in
        --gpu) want_gpu=yes; gpu_flag=$1 ;;
        --no-gpu) want_gpu=no; gpu_flag=$1 ;;
        # Kept in the environment, so they are still there when this script starts itself again
        --answers) [ $# -gt 1 ] || usage 2; export DHWANI_ANSWERS=$2; shift ;;
        --music) [ $# -gt 1 ] || usage 2; export DHWANI_MUSIC=$2; shift ;;
        --help) usage 0 ;;
        *) usage 2 ;;
    esac
    shift
done

say() { printf '\n%s\n' "$*"; }
stop() { printf '\nStopped: %s\n' "$1" >&2; shift; [ $# = 0 ] || printf '  %s\n' "$@" >&2; exit 1; }
given="${DHWANI_ANSWERS:-}${DHWANI_MUSIC:-}"  # not empty: the answers were given, so nothing is asked
interactive() { [ -t 0 ] && [ -z "$given" ]; }
need_answer() {  # what to add, question
    printf '\nAn answer is missing. Ask the user, then run this again with %s\n  %s\n' "$1" "$2" >&2
    exit 3
}
answer_for() { local pair; for pair in ${DHWANI_ANSWERS:-}; do [ "${pair%%=*}" != "$1" ] || printf '%s' "${pair#*=}"; done; }
ask() {  # name of the answer, question. Nobody to answer means no
    local answer
    if [ -n "$given" ]; then
        answer=$(answer_for "$1")
        [ -n "$answer" ] || need_answer "$1=yes or $1=no in --answers:" "$2"
        echo "$2 $answer"
        [ "$answer" = yes ] || return 1
        case "$1" in docker | nvidia-toolkit)
            [ -t 0 ] || [ "$(id -u)" = 0 ] || sudo -n true 2> /dev/null ||
                stop "This needs the user's password, which only they should type. They can run this in their own terminal:" "cd '$PWD' && bash setup.sh" ;;
        esac
        return 0
    fi
    [ -t 0 ] || return 1
    read -r -p "$2 [y/N] " answer
    [[ "$answer" =~ ^[Yy] ]]
}
for pair in ${DHWANI_ANSWERS:-}; do
    [[ "$pair" =~ ^(docker|gpu|nvidia-toolkit|better-lyrics|phone|firewall|keep-running|start-menu|desktop)=(yes|no)$ ]] ||
        { echo "This is not an answer that the setup knows: $pair" >&2; exit 2; }
done
[ "$want_gpu" != ask ] || [ -z "$(answer_for gpu)" ] || want_gpu=$(answer_for gpu)
as_root() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }

# --- .env, which may have Windows line endings ---
get() { [ -f .env ] || return 0; sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r' | sed "s/^[\"']\(.*\)[\"']\$/\1/"; }
unset_line() { local kept; kept=$(grep -v "^$1=" .env || true); printf '%s\n' "$kept" > .env; }
put() { unset_line "$1"; printf '%s=%s\n' "$1" "$2" >> .env; }

# --- Docker ---
in_wsl() { grep -qi microsoft /proc/version 2> /dev/null; }
me=$(id -un)
start_docker() { as_root systemctl start docker 2> /dev/null || as_root service docker start; }
with_group() {  # being in a new group normally needs a new login; sg gives it to this run
    [ -z "${DHWANI_IN_GROUP:-}" ] && command -v sg > /dev/null || return 0
    DHWANI_IN_GROUP=1 exec sg docker -c "bash ./setup.sh $gpu_flag"
}

if ! command -v docker > /dev/null; then
    by_hand=("sudo apt update && sudo apt install docker.io docker-compose-v2" "sudo usermod -aG docker \$USER"
        "In WSL, also run this in PowerShell before you open Ubuntu again:  wsl --shutdown")
    if ! command -v apt-get > /dev/null || ! grep -qiE '^ID(_LIKE)?=.*ubuntu' /etc/os-release; then
        stop "Docker is not installed. Install it for your system, then run this script again:" "https://docs.docker.com/engine/install/"
    fi
    say "Dhwani runs in Docker, which is not installed."
    ask docker "Install it now? It asks for your password, and lets $me run Docker." ||
        stop "Docker is needed. Install it, then open Ubuntu again and run this script:" "${by_hand[@]}"
    as_root apt-get update
    as_root apt-get install -y docker.io docker-compose-v2 || stop "Docker could not be installed. The reason is above."
    [ "$(id -u)" = 0 ] || as_root usermod -aG docker "$me"
    docker info > /dev/null 2>&1 || start_docker || true
fi
if ! problem=$(docker info 2>&1 > /dev/null); then
    case "$problem" in
        *"permission denied"*)
            if ! id -nG "$me" | grep -qw docker; then
                ask docker "Your user may not use Docker yet. Allow it? It asks for your password." && as_root usermod -aG docker "$me" ||
                    stop "Your user may not use Docker yet. Run this, then log out and in again (in WSL: wsl --shutdown in PowerShell):" \
                        "sudo usermod -aG docker \$USER"
            fi
            with_group
            stop "Log out and in again, then run this script again. In WSL, run this in PowerShell first:" "wsl --shutdown" ;;
        *)
            if ask docker "Docker is not running. Start it now? It asks for your password." && start_docker; then
                for _ in $(seq 30); do docker info 2>&1 | grep -qi "cannot connect" || break; sleep 1; done
                [ -n "${DHWANI_STARTED:-}" ] || DHWANI_STARTED=1 exec bash ./setup.sh ${gpu_flag:+"$gpu_flag"}
            fi
            stop "Docker is not running. Start it, then run this script again:" "sudo systemctl start docker" "or open Docker Desktop, if you use it" ;;
    esac
fi
find_compose() {
    if docker compose version > /dev/null 2>&1; then
        compose=(docker compose)
    elif [[ "$(docker-compose version --short 2> /dev/null)" =~ ^v?[2-9] ]]; then  # the same program, installed by itself
        compose=(docker-compose)
    else
        return 1
    fi
}
if ! find_compose; then
    if dpkg -s docker.io > /dev/null 2>&1 && ask docker "Docker Compose is missing or too old. Install it now? It asks for your password."; then
        as_root apt-get update
        as_root apt-get install -y docker-compose-v2 || true
    fi
    find_compose || stop "Docker Compose is missing or too old. Install it, then run this script again:" "sudo apt install docker-compose-v2"
fi

[ -f .env ] || { cp .env.example .env; echo "Made .env for your settings"; }

# --- Graphics card ---
smi=$(command -v nvidia-smi || true)
[ -n "$smi" ] || { [ ! -x /usr/lib/wsl/lib/nvidia-smi ] || smi=/usr/lib/wsl/lib/nvidia-smi; }
card=
[ -z "$smi" ] || card=$("$smi" --query-gpu=name --format=csv,noheader 2> /dev/null | head -n 1) || card=
docker_has_nvidia() { docker info 2> /dev/null | grep -qiE 'Runtimes:.*nvidia|Operating System: Docker Desktop'; }

if [ "$want_gpu" = yes ] && [ -z "$card" ]; then
    stop "No NVIDIA graphics card was found. Update its driver, or use:" "bash setup.sh --no-gpu"
fi
if [ "$want_gpu" = ask ]; then
    want_gpu=no
    if [ -n "$card" ]; then
        if [[ "$(get COMPOSE_FILE)" = *docker-compose.gpu.yml* ]]; then
            want_gpu=yes
            echo "Using your $card, as before (bash setup.sh --no-gpu turns it off)"
        else
            say "Found: $card. With it, voice commands are faster and lyrics better,"
            echo "but Dhwani is then built on this computer, which takes several GB and a while."
            if ask gpu "Use the graphics card?"; then want_gpu=yes; fi
        fi
    fi
fi
if [ "$want_gpu" = yes ] && ! docker_has_nvidia; then
    say "Docker needs the NVIDIA Container Toolkit to use the graphics card."
    command -v apt-get > /dev/null || stop "Install it for your system, then run this script again:" \
        "https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html"
    if ask nvidia-toolkit "Install it now from NVIDIA? It asks for your password and restarts Docker, with all running containers."; then
        keyring=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
        source=https://nvidia.github.io/libnvidia-container
        as_root apt-get update
        as_root apt-get install -y ca-certificates curl gnupg2
        curl -fsSL "$source/gpgkey" | as_root gpg --batch --yes --dearmor -o "$keyring"
        curl -fsSL "$source/stable/deb/nvidia-container-toolkit.list" | sed "s#deb https://#deb [signed-by=$keyring] https://#g" \
            | as_root tee /etc/apt/sources.list.d/nvidia-container-toolkit.list > /dev/null
        as_root apt-get update
        as_root apt-get install -y nvidia-container-toolkit
        as_root nvidia-ctk runtime configure --runtime=docker
        as_root systemctl restart docker
        docker_has_nvidia || stop "Docker still can't use the graphics card. To start without it:" "bash setup.sh --no-gpu"
    else
        echo "Not installed, so Dhwani starts without the graphics card."
        want_gpu=no
    fi
fi
if [ "$want_gpu" = yes ]; then
    put COMPOSE_PATH_SEPARATOR ,
    put COMPOSE_FILE "$GPU_FILES"
elif [[ "$(get COMPOSE_FILE)" = *docker-compose.gpu.yml* ]]; then
    unset_line COMPOSE_PATH_SEPARATOR
    unset_line COMPOSE_FILE
fi
model_page=https://huggingface.co/bodhan-ai/indic-transcribe-core
token_page="https://huggingface.co/settings/tokens/new?tokenType=read&displayName=Dhwani"
http_code() { printf 'Authorization: Bearer %s' "$(get HF_TOKEN)" | curl -s -I -o /dev/null -m 20 -w '%{http_code}' -H @- "$1" || true; }
token_problem() {  # says what is wrong with the token in .env, if anything. Only Hugging Face gets to see it
    command -v curl > /dev/null || return 0
    case "$(http_code "$model_page/resolve/main/config.json")" in 401 | 403) ;; *) return 0 ;; esac
    if [ "$(http_code https://huggingface.co/api/whoami-v2)" = 401 ]; then
        echo "Hugging Face doesn't know this token. Copy it again, or make a new one: $token_page"
    else
        echo "The token can't open the model yet. Log in with the account that made the token and accept the terms: $model_page"
    fi
}
if [ "$want_gpu" = yes ] && [ -n "$given" ]; then
    if [ -z "$(get HF_TOKEN)" ]; then
        if ask better-lyrics "Set up better lyrics for songs in Indian languages? They need a free Hugging Face token and about 15 GB more disk space."; then
            stop "The Hugging Face token is not in .env yet. The user does these steps, then run this again:" \
                "1. Log in or sign up, fill in the form and accept the terms: $model_page" \
                "2. Make a token of the type Read and copy it: $token_page" \
                "3. Paste it after HF_TOKEN= in $PWD/.env and save. Never put it in the chat. Wait until the user says that it is added"
        fi
    elif [ "$(answer_for better-lyrics)" != no ]; then
        problem=$(token_problem)
        [ -z "$problem" ] || stop "$problem" "The token is after HF_TOKEN= in $PWD/.env. To go on without fixing it, answer better-lyrics=no"
    fi
elif [ "$want_gpu" = yes ] && [ -z "$(get HF_TOKEN)" ]; then
    say "Optional: better lyrics for songs in Indian languages. They need a free Hugging Face token, a graphics card with"
    echo "4 GB of memory and about 15 GB more disk space. Without them, Whisper writes the lyrics, with more mistakes."
    if ask better-lyrics "Set up the better lyrics?"; then
        echo "1. Log in and accept the terms: https://huggingface.co/bodhan-ai/indic-transcribe-core"
        echo "2. Make a token of the type Read: https://huggingface.co/settings/tokens"
        while read -r -s -p "3. Paste it here (it stays hidden), or press Enter to skip: " token && echo && [ -n "$token" ]; do
            token=${token//[[:space:]]/}
            if [[ "$token" =~ ^hf_[A-Za-z0-9]+$ ]]; then put HF_TOKEN "$token"; echo "Saved in .env on this computer"; token_problem; break; fi
            echo "That is not a token. It starts with hf_"
        done
        unset token
    fi
fi

# --- Ports: another program may have them. In WSL, that can be a Windows program ---
windows_ports=
if in_wsl && command -v powershell.exe > /dev/null; then
    windows_ports=$(powershell.exe -NoProfile -Command '(Get-NetTCPConnection -State Listen).LocalPort' < /dev/null 2> /dev/null | tr -d '\r') || windows_ports=
fi
busy() { [ -n "$(ss -ltnH "sport = :$1" 2> /dev/null)" ] || grep -qx "$1" <<< "$windows_ports"; }
choose_port() {  # name, usual port, a port that is already given away
    local port first
    port=$(get "$1"); port=${port:-$2}; first=$port
    while busy "$port" || [ "$port" = "$3" ]; do port=$((port + 1)); done
    [ "$port" = "$first" ] || { echo "Port $first is in use, so Dhwani takes $port"; put "$1" "$port"; }
    chosen=$port
}
if [ -n "$("${compose[@]}" ps -q 2> /dev/null)" ]; then  # Dhwani runs already: the ports are its own
    http=$(get DHWANI_HTTP_PORT); http=${http:-8000}
    https=$(get DHWANI_HTTPS_PORT); https=${https:-8443}
else
    choose_port DHWANI_HTTP_PORT 8000 ""; http=$chosen
    choose_port DHWANI_HTTPS_PORT 8443 "$http"; https=$chosen
fi

# --- Phone: it needs this computer's address on the Wi-Fi ---
windows() { powershell.exe -NoProfile -Command "$1" < /dev/null 2> /dev/null | tr -d '\r'; }
# Docker inside WSL is only open to this computer. Windows can pass on what phones send, which an administrator must allow
needs_relay() { in_wsl && ! docker info 2> /dev/null | grep -q 'Operating System: Docker Desktop'; }
relay_note="Lets phones reach Dhwani. The scheduled task with the same name repairs the connection when you log in."
relay_ready() {  # address
    local state port
    # After a restart, Windows can still list the connection without using it, so also see if it listens
    state=$(windows "netsh interface portproxy show v4tov4; \$rule = Get-NetFirewallRule -DisplayName 'Dhwani for phones'; \$rule.Description
        (\$rule | Get-NetFirewallPortFilter).LocalPort -join ','
        Get-NetTCPConnection -State Listen -LocalAddress $1 | ForEach-Object { 'listens ' + \$_.LocalPort }") || return 1
    for port in "$http" "$https"; do
        grep -qE "^${1//./\\.} +$port +127\.0\.0\.1 +$port *$" <<< "$state" && grep -qx "listens $port" <<< "$state" || return 1
    done
    grep -qx "$http,$https" <<< "$state" && grep -qxF "$relay_note" <<< "$state"
}
relay() {  # new address, old address
    local port address task=
    for port in "$http" "$https"; do
        for address in $1 $2; do task+="netsh interface portproxy delete v4tov4 listenaddress=$address listenport=$port; "; done
        task+="netsh interface portproxy add v4tov4 listenaddress=$1 listenport=$port connectaddress=127.0.0.1 connectport=$port; "
    done
    task+="Remove-NetFirewallRule -DisplayName 'Dhwani for phones' -ErrorAction SilentlyContinue; "
    task+="New-NetFirewallRule -DisplayName 'Dhwani for phones' -Description '$relay_note' -Direction Inbound -Action Allow -Protocol TCP -LocalPort $http,$https -RemoteAddress LocalSubnet; "
    # Waits for the Wi-Fi, then restarts the Windows service that passes the data on, but only if it isn't listening
    task+="\$repair = { foreach (\$try in 1..20) {
        if (Get-NetIPAddress -IPAddress $1 -ErrorAction SilentlyContinue) {
            if (@(Get-NetTCPConnection -State Listen -LocalAddress $1 -LocalPort $http,$https -ErrorAction SilentlyContinue).Count -ge 2) { break }
            Restart-Service iphlpsvc -Force
        }
        Start-Sleep 5
    } }
    \$code = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes(\$repair.ToString()))
    Register-ScheduledTask -TaskName 'Dhwani for phones' -Description '$relay_note' -User SYSTEM -RunLevel Highest -Force \`
        -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Action (New-ScheduledTaskAction -Execute powershell.exe -Argument \"-NoProfile -EncodedCommand \$code\") \`
        -Settings (New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries)
    & \$repair"
    task=$(printf '%s' "$task" | iconv -t UTF-16LE | base64 -w 0)
    windows "Start-Process powershell.exe -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList '-NoProfile','-EncodedCommand','$task'" || true
    relay_ready "$1"
}
# Windows stops Ubuntu soon after its last window closes. A shortcut in the Startup folder keeps it running without one
# It was named Dhwani at first, like the app in the Start menu
startup="\$file = [Environment]::GetFolderPath('Startup') + '\\Keep Dhwani running.lnk'; \$old = [Environment]::GetFolderPath('Startup') + '\\Dhwani.lnk'
    if (Test-Path \$old) { Move-Item \$old \$file -Force }; \$link = (New-Object -ComObject WScript.Shell).CreateShortcut(\$file)"
stays_on() { windows "$startup; \$link.Arguments" | grep -qF -- " -d ${WSL_DISTRO_NAME:-Ubuntu} "; }
keep_on() {
    windows "$startup; \$link.TargetPath = [Environment]::SystemDirectory + '\\conhost.exe'
        \$link.Arguments = '--headless wsl.exe -d ${WSL_DISTRO_NAME:-Ubuntu} --exec sleep infinity'
        \$link.Description = 'Keeps Dhwani running'; \$link.Save(); Start-Process \$link.FullName" || true
    stays_on
}
saved=$(get DHWANI_HOST); phone=$saved; wifi=
home_only='^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)[0-9.]+$'
if in_wsl; then
    ! command -v powershell.exe > /dev/null || wifi=$(windows '$r = Get-NetRoute -DestinationPrefix 0.0.0.0/0 | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
        (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $r.InterfaceIndex).IPAddress' | grep -E "$home_only" | head -n 1) || wifi=
elif command -v ip > /dev/null; then
    # Only asks which address would be used: nothing is sent
    wifi=$(ip -4 route get 1.1.1.1 2> /dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | grep -E "$home_only") || wifi=
fi
if [ -n "$wifi" ] && [ -z "$phone" ]; then
    echo
    if ask phone "Use Dhwani on your phone or tablet too? It must be on the same Wi-Fi as this computer."; then phone=$wifi; fi
elif [ -n "$wifi" ] && [[ "$phone" =~ ^[0-9.]+$ ]] && [ "$phone" != "$wifi" ] && { in_wsl || ! ip -4 -o addr | grep -qF " $phone/"; }; then
    echo "This computer's address changed from $phone to $wifi. Phones need the new one, so set them up again."
    phone=$wifi
fi
if [ -n "$phone" ] && [ "$phone" = "$wifi" ] && needs_relay && ! relay_ready "$phone"; then
    say "Windows must let devices on your Wi-Fi reach Dhwani, on ports $http and $https. Don't do this on a public Wi-Fi."
    echo "It also adds a task that checks the connection when you log in, as a restart of the computer can break it."
    if ask firewall "Allow it? Windows then asks for permission."; then
        relay "$phone" "$saved" || { echo "Windows didn't allow it, so phones can't reach Dhwani yet. Run this script again to retry."; phone=$saved; }
    else
        phone=$saved
    fi
fi
[ "$phone" = "$saved" ] || put DHWANI_HOST "$phone"
always_on=
if needs_relay && command -v powershell.exe > /dev/null; then
    if stays_on; then
        always_on=1
    else
        echo
        if ask keep-running "Start Dhwani with Windows and keep it running without an Ubuntu window? It uses some memory all the time."; then
            if keep_on; then always_on=1; else echo "Windows didn't save it, so keep an Ubuntu window open."; fi
        fi
    fi
fi

# --- App: in WSL, Start menu and desktop entries that open Dhwani in a window of its own. Windows lets only people pin to the taskbar ---
app() { powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w start-menu.ps1)" -Port "$http" "$@" < /dev/null > /dev/null 2>&1; }
if { [ -t 0 ] || [ -n "$given" ]; } && in_wsl && command -v powershell.exe > /dev/null; then
    if ! app && echo && ask start-menu "Add Dhwani to the Start menu? It then opens in its own window, like an app."; then
        if app -Add; then
            echo "Added. Press the Windows key and type Dhwani. To pin it to the taskbar, right-click it there."
        else
            echo "It could not be added. Your browser can also install Dhwani as an app."
        fi
    fi
    if ! app -Desktop && echo && ask desktop "Put Dhwani on the desktop too?"; then
        if app -Desktop -Add; then echo "Added to the desktop."; else echo "It could not be added to the desktop."; fi
    fi
fi

# --- Update button in Dhwani: the system learns to open the update of this folder ---
link_problem=""
link_update() {  # 1: it failed, and link_problem may say why. 2: not possible here
    if in_wsl; then
        command -v powershell.exe > /dev/null || return 2
        local copy=()
        # A copy from the Windows command is updated by that. Git's own copies, and folders inside Ubuntu, are updated here
        [[ "$PWD" =~ ^/mnt/[a-z]/ && ! -d .git ]] || copy=(-Distro "${WSL_DISTRO_NAME:-Ubuntu}" -Script "$PWD/update.sh")
        link_problem=$(powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w update.ps1)" -Register "${copy[@]}" < /dev/null 2>&1) && return
        link_problem=$(printf '%s' "$link_problem" | tr -d '\r' | tr '\n' ' ' | cut -c 1-300)
        return 1
    fi
    [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-mime > /dev/null || return 2
    [[ "$PWD" != *[\"\`\$\\%]* ]] || { unset_line DHWANI_UPDATE_LINK; return 2; }  # a .desktop file has its own rules for these
    local apps=${XDG_DATA_HOME:-$HOME/.local/share}/applications
    mkdir -p "$apps" && printf '%s\n' "[Desktop Entry]" "Type=Application" "Name=Dhwani update" "Exec=bash \"$PWD/update.sh\"" "Terminal=true" \
        "NoDisplay=true" "MimeType=x-scheme-handler/dhwani-update;" > "$apps/dhwani-update.desktop" || return 1
    xdg-mime default dhwani-update.desktop x-scheme-handler/dhwani-update 2> /dev/null || return 1
}
if [ -t 0 ] || [ -n "$given" ]; then
    linked=0; link_update || linked=$?
    if [ $linked = 0 ]; then
        put DHWANI_UPDATE_LINK 1
    elif [ "$(get DHWANI_UPDATE_LINK)" = 1 ]; then  # one failed try doesn't mean that the button stopped working
        say "The Update button in Dhwani could not be checked, so it stays as it was. $link_problem"
    elif [ $linked = 1 ]; then
        say "The Update button in Dhwani could not be set up. It shows a command to copy instead. $link_problem"
    fi
fi

# --- Songs ---
has_music() { [ -n "$(find "$1" -type f \( -iname '*.mp3' -o -iname '*.flac' -o -iname '*.m4a' -o -iname '*.ogg' -o -iname '*.opus' -o -iname '*.wav' \) -print -quit 2> /dev/null)" ]; }
songs=$(get DHWANI_SONGS); songs=${songs:-./songs}
[ "$songs" != ./songs ] || mkdir -p songs
save_songs() {  # a folder as typed. Says why if Docker can't use it
    local folder=$1 quote="'"
    [[ "$folder" != "~"* ]] || folder=$HOME${folder#"~"}
    if in_wsl && [[ "$folder" =~ ^[A-Za-z]:[\\/] ]]; then folder=$(wslpath -u "$folder" 2> /dev/null) || folder=; fi
    if [ -z "$folder" ] || [ ! -d "$folder" ]; then echo "There is no such folder."; return 1; fi
    folder=$(cd "$folder" && pwd)
    if [[ "$folder" = *[:\"\\]* || ( "$folder" = *"'"* && "$folder" = *'$'* ) ]]; then
        echo "Docker can't use a folder with these characters in its name."; return 1
    fi
    songs=$folder
    [[ "$songs" != *"'"* ]] || quote='"'
    put DHWANI_SONGS "$quote$songs$quote"
    echo "Using $songs"
}
if [ "${DHWANI_MUSIC:-}" = songs ]; then
    mkdir -p songs; songs=./songs; put DHWANI_SONGS ./songs
elif [ -n "${DHWANI_MUSIC:-}" ]; then
    save_songs "$DHWANI_MUSIC" || stop "Dhwani can't use this music folder: $DHWANI_MUSIC"
fi
[ -d "$songs" ] || stop "The music folder in .env doesn't exist: DHWANI_SONGS=$songs" "In WSL, C:\\Music is /mnt/c/Music"
if [ -n "$given" ] && [ -z "${DHWANI_MUSIC:-}" ] && [ "$songs" = ./songs ] && ! has_music songs; then
    need_answer "--music and the folder, or --music songs to use $PWD/songs:" \
        "Where is your music? Dhwani also saves covers and new songs there, and moves songs that you delete in Dhwani to .deleted inside it."
fi
if [ "$songs" = ./songs ] && interactive && ! has_music songs; then
    say "Where is your music? Dhwani can use the folder you already have. It then also saves covers and new"
    echo "songs there, and moves songs that you delete in Dhwani to a folder named .deleted inside it."
    while read -e -r -p "Type its path, or press Enter to skip: " folder && [ -n "$folder" ]; do
        folder=${folder#[\"\']}; folder=${folder%[\"\']}
        if save_songs "$folder"; then break; fi
    done
fi
if ! has_music "$songs"; then
    say "There is no music yet in $(cd "$songs" && pwd)"
    ! interactive || read -r -p "Copy some there now if you like, then press Enter. " || true
fi

# --- Start ---
say "Starting Dhwani. The first time takes a few minutes."
start=(up -d)
if [ "$want_gpu" = yes ]; then
    start+=(--build)
else
    "${compose[@]}" pull || true  # the newest version. Without internet, the one that is already here starts
fi
"${compose[@]}" "${start[@]}" || stop "Docker could not start Dhwani. The reason is above."
answers() {
    if command -v curl > /dev/null; then curl -s -o /dev/null -m 5 "http://localhost:$http/api/health"; return; fi
    docker inspect -f '{{.State.Health.Status}}' "$("${compose[@]}" ps -q dhwani)" 2> /dev/null | grep -qx healthy
}
open_page() {
    interactive && [ -z "${DHWANI_FROM_APP:-}" ] || return 0
    if in_wsl; then
        ! command -v powershell.exe > /dev/null || powershell.exe -NoProfile -Command "Start-Process '$1'" < /dev/null > /dev/null 2>&1 || true
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open > /dev/null; then
        xdg-open "$1" > /dev/null 2>&1 &
    fi
}
SECONDS=0
told=
while [ "$SECONDS" -lt 900 ]; do
    if answers; then
        say "Dhwani is ready: http://localhost:$http"
        echo "For lyrics, choose Add > Fetch details and lyrics."
        [ -z "$phone" ] || echo "For your phone, open Offline in Dhwani and scan the code, or go there to http://${phone%%[, ]*}:$http/phone"
        if [ -z "$always_on" ] && in_wsl; then echo "Keep an Ubuntu window open, or Dhwani may stop."; fi
        if [ -n "${DHWANI_IN_GROUP:-}" ]; then
            echo "Before you use docker commands yourself, log out and in again (in WSL: wsl --shutdown in PowerShell)."
        fi
        open_page "http://localhost:$http"
        exit 0
    fi
    [ -z "$("${compose[@]}" ps -q --status restarting 2> /dev/null)" ] || break  # it can't start
    if [ -z "$told" ] && [ "$SECONDS" -gt 30 ]; then
        told=1
        echo "Still starting. The first time, Dhwani reads all your songs, which takes longer for a large collection."
    fi
    sleep 1
done
stop "Dhwani has not answered yet. See what it is doing:" "${compose[*]} logs --tail 50"
