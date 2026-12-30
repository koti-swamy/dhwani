#!/usr/bin/env bash
# Updates this copy of Dhwani from Git. The Update button in Dhwani opens it, through a dhwani-update: link that the setup adds.
{  # read as a whole, because git pull may replace this file
    cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
    echo "Updating Dhwani in $PWD"
    export DHWANI_FROM_APP=1 # the page that asked reloads by itself, so the setup needn't open another one
    if [ ! -d .git ]; then
        echo "Stopped: this copy wasn't made with Git. Get it with: git clone https://github.com/koti-swamy/dhwani.git"
    elif git pull --ff-only; then
        bash setup.sh
    else
        echo "Stopped: Git could not get the new version. The reason is above."
    fi
    echo
    read -r -p "Press Enter to close this window. " || true
    exit
}
