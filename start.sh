#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

downloaded="${DOWNLOADED_DIR:-Downloaded}"
python_bin="${PYTHON:-./venv/bin/python}"

if [[ ! -x "$python_bin" ]]; then
  echo "Python 不存在或不可执行：$python_bin" >&2
  exit 1
fi

count_mode_files() {
  local user_dir="$1"
  local pattern="$2"
  local paths=()

  for mode in post like mix; do
    if [[ -d "$user_dir/$mode" ]]; then
      paths+=("$user_dir/$mode")
    fi
  done

  if ((${#paths[@]} == 0)); then
    printf '0'
    return
  fi

  find "${paths[@]}" -type f -name "$pattern" | wc -l | tr -d '[:space:]'
}

count_asr_files() {
  local user_dir="$1"

  if [[ ! -d "$user_dir/asr" ]]; then
    printf '0'
    return
  fi

  find "$user_dir/asr" -type f -name '*.txt' | wc -l | tr -d '[:space:]'
}

while true; do
  user_dirs=()
  if [[ -d "$downloaded" ]]; then
    while IFS= read -r user_dir; do
      user_dirs+=("$user_dir")
    done < <(find "$downloaded" -maxdepth 1 -type d -name 'user_*' | sort)
  fi

  echo "当前频道："
  printf ' 0) 增加下载频道\n'
  for i in "${!user_dirs[@]}"; do
    user_dir="${user_dirs[$i]}"
    mp4_count="$(count_mode_files "$user_dir" '*.mp4')"
    mp3_count="$(count_mode_files "$user_dir" '*.mp3')"
    asr_count="$(count_asr_files "$user_dir")"
    sidecar_count="$(count_mode_files "$user_dir" '*.txt')"

    printf '%2d) %s  视频:%s  独立音频:%s  ASR:%s  同目录txt:%s\n' \
      "$((i + 1))" "$(basename "$user_dir")" "$mp4_count" "$mp3_count" "$asr_count" "$sidecar_count"
  done

  printf '选择频道编号：'
  read -r choice

  if [[ ! "$choice" =~ ^[0-9]+$ ]]; then
    echo "无效编号：$choice" >&2
    exit 1
  fi

  if ((choice == 0)); then
    printf '输入抖音频道主页链接：'
    read -r channel_link
    if [[ -z "$channel_link" ]]; then
      echo "频道链接不能为空" >&2
      exit 1
    fi
    exec "$python_bin" download_start.py --add-link "$channel_link"
  fi

  if ((choice < 1 || choice > ${#user_dirs[@]})); then
    echo "编号超出范围：$choice" >&2
    exit 1
  fi

  selected="${user_dirs[$((choice - 1))]}"
  while true; do
    printf '\n已进入：%s\n' "$(basename "$selected")"
    printf ' 1) 检查并补齐频道下载\n'
    printf ' 2) ASR 转写（MP3 优先，缺失时从视频提取）\n'
    printf ' 3) 返回频道列表\n'
    printf ' 4) 退出\n'
    printf '选择下一步：'
    read -r action

    case "$action" in
      1)
        "$python_bin" download_start.py --channel-dir "$selected"
        ;;
      2)
        echo
        "$python_bin" batch_asr.py "$selected" --show-model "$@"
        printf '输入：优先使用独立 MP3；缺失时从同作品 MP4 提取音轨\n'
        printf '输出：频道 asr/ 目录及源 MP3/MP4 同目录的 TXT\n'
        printf '确认开始 ASR？[y/N] '
        read -r answer
        if [[ "$answer" == "y" || "$answer" == "yes" ]]; then
          "$python_bin" batch_asr.py "$selected" "$@"
        else
          echo "已取消 ASR。"
        fi
        ;;
      3)
        break
        ;;
      4)
        exit 0
        ;;
      *)
        echo "无效操作：$action" >&2
        exit 1
        ;;
    esac
  done
done
