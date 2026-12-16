#include "distance.h"
#include "kernels/attn/attn.h"
#include <cstdio>
#include <stdexcept>

extern "C" __declspec(dllexport) int h3_distance_probe(
    const __nv_bfloat16* q, const __nv_bfloat16* k, const __nv_bfloat16* v, __nv_bfloat16* output,
    void* work, std::size_t bytes, int offset, int t, int h, int w, float scale, float temporal, cudaStream_t stream) {
  try {
    using namespace h3::attn;
    const int rows = offset + t * h * w;
    distance::Scope use({offset, rows, w, w*h, 1.f / w, 1.f / (w*h), temporal*temporal,
                         scale == 0 ? 0.f : -1.4426950408889634f / scale});
    Args a{};
    a.q = q;
    a.k = k;
    a.v = v;
    a.out = output;
    a.workspace = work;
    a.workspace_bytes = bytes;
    a.heads = 1;
    a.rows = rows;
    a.device.smem_per_sm = 102400;
    a.path = Path::mma_fp8;
    Plan plan{};
    plan.rows.active_rows = rows;
    attend(a, plan, stream);
    return distance::launches();
  } catch (const std::exception& error) {
    std::fprintf(stderr, "probe: %s\n", error.what());
    return -1;
  }
}
