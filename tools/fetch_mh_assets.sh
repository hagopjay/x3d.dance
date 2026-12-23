#!/usr/bin/env bash
# Fetch the MakeHuman CC0 assets the dancers are built from (base mesh hm08,
# macro targets, default rig + weights, eyes; hair, clothes, shoes, eyebrows,
# eyelashes). Sparse, pinned clones into third_party/ (gitignored).
#   bash tools/fetch_mh_assets.sh && MH_ROOT=third_party/makehuman/makehuman/data \
#     MH_ASSETS=third_party/makehuman-core/data python3 tools/build_web.py
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p third_party && cd third_party
MH_COMMIT=a8bc2d54ff0ac92e78ff71431b1023eda42bf482      # makehumancommunity/makehuman
CORE_COMMIT=06e129ac920593f9f315e03d6d5b3f843504de7f    # vidya-hub/makehuman-core (system-asset mirror)
fetch() { # url dir commit paths...
  local url=$1 dir=$2 commit=$3; shift 3
  if [ ! -d "$dir/.git" ]; then
    GIT_LFS_SKIP_SMUDGE=1 git clone -q --filter=blob:none --no-checkout "$url" "$dir"
  fi
  git -C "$dir" sparse-checkout init --no-cone
  git -C "$dir" sparse-checkout set --no-cone "$@"
  git -C "$dir" fetch -q --depth 1 origin "$commit" 2>/dev/null || true
  git -C "$dir" checkout -q "$commit"
  echo "$dir @ $commit"
}
fetch https://github.com/makehumancommunity/makehuman makehuman $MH_COMMIT \
  '/makehuman/data/3dobjs/' '/makehuman/data/targets/macrodetails/' '/makehuman/data/targets/breast/female-young*' '/makehuman/data/targets/breast/breast-*' \
  '/makehuman/data/targets/buttocks/' '/makehuman/data/targets/torso/' '/makehuman/data/targets/armslegs/' '/makehuman/data/targets/cheek/' '/makehuman/data/targets/chin/' '/makehuman/data/targets/eyebrows/' '/makehuman/data/targets/eyes/' '/makehuman/data/targets/head/' '/makehuman/data/targets/mouth/' '/makehuman/data/targets/neck/' '/makehuman/data/targets/nose/' '/makehuman/data/rigs/' '/makehuman/data/eyes/' '/LICENSE.md'
fetch https://github.com/vidya-hub/makehuman-core makehuman-core $CORE_COMMIT \
  '/data/skins/young_african_female/' '/data/skins/young_caucasian_male/' '/data/hair/ponytail01/' '/data/hair/short02/' '/data/clothes/female_sportsuit01/' '/data/clothes/male_casualsuit06/' \
  '/data/clothes/shoes01/' '/data/clothes/shoes05/' '/data/eyebrows/eyebrow001/' '/data/eyelashes/eyelashes01/'
echo "MH_ROOT=$(pwd)/makehuman/makehuman/data MH_ASSETS=$(pwd)/makehuman-core/data"
