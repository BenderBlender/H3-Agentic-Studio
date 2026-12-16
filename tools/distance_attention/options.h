#pragma once
#include "distance.h"
#include "core/os.h"
#include "models/h3/layout.h"
#include <cmath>
#include <cstdio>
#include <sstream>
#include <stdexcept>
#include <string>

namespace h3::model::distance {
struct Settings {
  float scale = 0, temporal = 0, start = 0, end = 0;
};

inline Settings load() {
  const auto raw = os::env_var("TELA_H3_DISTANCE");
  if (raw.empty()) return {};
  Settings s;
  std::istringstream in(raw);
  std::string trailing;
  if (!(in >> s.scale >> s.temporal >> s.start >> s.end) || in >> trailing ||
      !(s.scale >= 1 && s.scale <= 100 && s.temporal >= .1f && s.temporal <= 10 &&
        s.start >= s.end && s.start <= 20 && s.end >= 0 && s.end <= 5))
    throw std::invalid_argument("Invalid TELA_H3_DISTANCE: expected scale temporal start end");
  return s;
}

inline attn::distance::Grid grid(const layout::Layout& layout, float sigma) {
  static const Settings settings = load();
  if (settings.scale == 0 || sigma > settings.start || sigma < settings.end) return {};
  const auto& video = layout.segments.back();
  if (video.kind != layout::Kind::video || video.end != layout.rows || video.end > 4000000 ||
      video.t < 1 || video.t > 4096 || video.h < 1 || video.h > 4096 || video.w < 1 || video.w > 4096 ||
      std::int64_t(video.t) * video.h * video.w != video.end - video.begin)
    throw std::runtime_error("Distance attention requires target video in packed THW order");
  const int plane = video.h * video.w;
  return {video.begin, video.end, video.w, plane, 1.f / video.w, 1.f / plane,
          settings.temporal * settings.temporal, -1.4426950408889634f / settings.scale};
}
}
