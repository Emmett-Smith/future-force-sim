#!/usr/bin/env bash
# Make the narrated briefing video of one saved replay (Wave 4 B4), 1280x720 MP4.
#   bash scripts/make_briefing_video.sh <replay-run-id> <out.mp4> [voiceover-dir]
# Needs: a built viewer (scripts/build_viewer.sh) with that replay, node + web/node_modules (playwright), ffmpeg.
# voiceover-dir holds seg0.mp3, seg1.mp3, ... one per segment (record your own, or use any TTS on the texts
# printed by step 1). Without it the video is captions only, timed for reading.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="$1"; OUT="$2"; VO="${3:-}"
PORT=8792; TMP="$(mktemp -d)"
mkdir -p "$ROOT/web/.viewer-serve" && ln -sfn ../dist-viewer "$ROOT/web/.viewer-serve/future-force-sim"
python3 -m http.server $PORT --bind 127.0.0.1 --directory "$ROOT/web/.viewer-serve" >/dev/null 2>&1 & SRV=$!
trap 'kill $SRV 2>/dev/null; rm -rf "$TMP"' EXIT
sleep 1
BASE="http://127.0.0.1:$PORT/future-force-sim/"
node "$ROOT/scripts/record_briefing.mjs" segments "$BASE" "$RUN" > "$TMP/segs.json"
N=$(python3 -c "import json;print(len(json.load(open('$TMP/segs.json'))))")
python3 -c "import json;[print(f'--- seg{i}: {s[\"title\"]}\n{s[\"narration\"]}') for i,s in enumerate(json.load(open('$TMP/segs.json')))]"
DURS=""
if [[ -n "$VO" ]]; then
  for ((i=0;i<N;i++)); do d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$VO/seg$i.mp3"); DURS+="$(python3 -c "print(round($d+1.0,2))"),"; done
  DURS="${DURS%,}"
fi
REC=$(node "$ROOT/scripts/record_briefing.mjs" record "$BASE" "$RUN" "$TMP/raw.webm" "$DURS")
LEAD=$(python3 -c "import json;print(json.loads('''$REC''')['lead_in_s'])")
if [[ -n "$VO" ]]; then
  IFS=, read -ra D <<< "$DURS"; IN=""; F=""; L=""
  for ((i=0;i<N;i++)); do IN+=" -i $VO/seg$i.mp3"; F+="[$((i+1)):a]apad,atrim=duration=${D[$i]},asetpts=N/SR/TB[a$i];"; L+="[a$i]"; done
  TOT=$(python3 -c "print(sum(map(float,'$DURS'.split(',')))+1.0)")
  ffmpeg -y -v error -ss "$LEAD" -i "$TMP/raw.webm" $IN -filter_complex "${F}${L}concat=n=$N:v=0:a=1[a]" -map 0:v -map "[a]" -t "$TOT" \
    -c:v libx264 -preset slow -crf 23 -pix_fmt yuv420p -r 30 -c:a aac -b:a 128k -movflags +faststart "$OUT"
else
  ffmpeg -y -v error -ss "$LEAD" -i "$TMP/raw.webm" -c:v libx264 -preset slow -crf 23 -pix_fmt yuv420p -r 30 -movflags +faststart "$OUT"
fi
echo "wrote $OUT"
