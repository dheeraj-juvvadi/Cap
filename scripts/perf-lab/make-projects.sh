set -euo pipefail
make_project() {
  local project="$1" bf="$2" loops="$3" output="$1.cap/content/display.mp4"
  test ! -e "$project.cap" && test ! -e "$project-seed.mp4" || return 1
  mkdir -p "$project.cap/content"
  printf '%s\n' '{"platform":"MacOS","pretty_name":"Keyframe benchmark","segments":[{"display":{"path":"content/display.mp4","fps":30,"start_time":0}}],"status":{"status":"Complete"}}' > "$project.cap/recording-meta.json"
  ffmpeg -nostdin -v error -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 10 -c:v libx264 -threads 3 -preset veryfast -pix_fmt yuv420p -crf 18 -g 60 -bf "$bf" -sc_threshold 0 -an "$project-seed.mp4"
  ffmpeg -nostdin -v error -stream_loop "$loops" -i "$project-seed.mp4" -map 0:v -c copy "$output"
  du -h "$output"
  ffprobe -v error -select_streams v -show_entries stream=codec_name,duration,nb_frames,has_b_frames,width,height -of csv=p=0 "$output"
}
make_project reordered 3 59
make_project baseline 0 59
