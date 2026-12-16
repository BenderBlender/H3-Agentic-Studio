// stdin clocks the same mapped byte used by the engine. Optional CUDA stream smoke test.
#include "core/duty.h"
#include "core/os.h"
#include <iostream>
#include <filesystem>
#include <string_view>

int main(int argc, char** argv) {
  const bool real_stream = argc == 3 && std::string_view(argv[2]) == "--stream";
  if (argc != 2 && !real_stream) return 1;
  if (real_stream) CUDA_CHECK(cudaStreamSynchronize(nullptr));
  h3::os::MappedFile file{std::filesystem::path(argv[1])};
  if (file.size() != 1) return 2;
  auto* byte = reinterpret_cast<const volatile std::uint8_t*>(file.data());
  h3::gpu::DutyScope scope(100, nullptr, byte);
  auto* pacer = h3::gpu::active_pacer();
  h3::gpu::DutyPacer manual(70);
  manual.follow(70, byte);
  for (int tick; std::cin >> tick;) {
    pacer->refresh();
    manual.refresh();
    double sleep = 0;
    if (real_stream) {
      // Exercise the production synchronization path without creating a high GPU load.
      h3::gpu::PaceWindow window;
      h3::gpu::pace(nullptr);
      std::this_thread::sleep_for(std::chrono::milliseconds(120));
      const auto before = h3::gpu::DutyPacer::Clock::now();
      h3::gpu::pace(nullptr);
      sleep = std::chrono::duration<double, std::milli>(h3::gpu::DutyPacer::Clock::now() - before).count();
    } else {
      pacer->pace_elapsed(120., [&](double ms) { sleep += ms; return ms; });
    }
    std::cout << pacer->duty() << " " << manual.duty() << " " << sleep << std::endl;
  }
}
