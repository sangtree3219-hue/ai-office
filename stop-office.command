#!/bin/bash
# AI 사무실(8126)과 채용공고 앱(8125) 끄기 (macOS)
for port in 8126 8125; do
  pid=$(lsof -tiTCP:$port -sTCP:LISTEN 2>/dev/null)
  [ -n "$pid" ] && kill $pid && echo "껐어요: $port"
done
