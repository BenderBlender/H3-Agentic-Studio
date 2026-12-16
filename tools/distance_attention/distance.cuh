#pragma once
#include "distance.h"
#include "kernels/attn/rows.cuh"

namespace h3::attn::distance {

Grid& current() {
  static thread_local Grid grid{};
  return grid;
}

int& launches() {
  static thread_local int count = 0;
  return count;
}

struct Point {
  int x, y, t;
};

__device__ __forceinline__ Point locate(int row, const Grid& g) {
  const int n = row - g.begin;
  const int t = __float2int_rd((float(n) + 0.5f) * g.inverse_plane);
  const int rem = n - t * g.plane;
  const int y = __float2int_rd((float(rem) + 0.5f) * g.inverse_width);
  return {rem - y * g.width, y, t};
}

__device__ __forceinline__ float square(int n) { return float(n * n); }

__device__ __forceinline__ float bias(const Point& a, const Point& b, const Grid& g) {
  const float space = square(a.x - b.x) + square(a.y - b.y);
  return g.penalty * sqrtf(fmaf(g.time_squared, square(a.t - b.t), space));
}

// Dense rows follow the original packed sequence. FP8 tiles permute their keys in groups of 16.
__device__ __forceinline__ void apply(const Grid& g, int q, int tile_begin, int lane,
                                      float (&scores)[8][4], const float (&scale)[2], float (&top)[2]) {
  if (q + 8 < g.begin || q >= g.end || tile_begin + tile <= g.begin) return;
  const Point a = locate(q, g), b = locate(q + 8, g);
  const float s0 = q >= g.begin && scale[0] > 0 ? 1.f / scale[0] : 0.f;
  const float s1 = q + 8 < g.end && q + 8 >= g.begin && scale[1] > 0 ? 1.f / scale[1] : 0.f;
  top[0] = top[1] = -3.e38f;
#pragma unroll
  for (int col = 0; col < 8; ++col) {
    const int first = tile_begin + key_of(col * 8 + (lane & 3) * 2);
#pragma unroll
    for (int pair = 0; pair < 2; ++pair) {
      const int kr = first + pair;
      const Point k = locate(kr, g);
      const bool target = kr >= g.begin && kr < g.end;
      float& x = scores[col][pair];
      float& y = scores[col][pair + 2];
      if (target) {
        x = fmaf(s0, bias(a, k, g), x);
        y = fmaf(s1, bias(b, k, g), y);
      }
      top[0] = fmaxf(top[0], x);
      top[1] = fmaxf(top[1], y);
    }
  }
}

}
