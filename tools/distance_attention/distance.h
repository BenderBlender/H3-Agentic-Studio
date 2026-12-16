#pragma once

#include <cuda_runtime_api.h>

namespace h3::attn::distance {
struct Grid {
  int begin, end, width, plane;
  float inverse_width, inverse_plane, time_squared, penalty;
};

Grid& current();
int& launches();

class Scope {
 public:
  explicit Scope(Grid grid) : previous_(current()), count_(launches()) {
    current() = grid;
    launches() = 0;
  }
  ~Scope() {
    current() = previous_;
    launches() = count_;
  }
  Scope(const Scope&) = delete;
  Scope& operator=(const Scope&) = delete;

 private:
  Grid previous_;
  int count_;
};
}
