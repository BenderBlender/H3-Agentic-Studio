"""Small asymmetric grid for Compute Sanitizer, using Tela's actual compiled kernel without Torch."""
import ctypes as c
import os
from pathlib import Path

bin_dir = Path(__file__).resolve().parents[2]/"work/distance_attention/bin"
search = os.add_dll_directory(str(bin_dir))
shared_bin = Path(__file__).resolve().parents[2]/"bin"
shared_search = os.add_dll_directory(str(shared_bin))
runtime = c.WinDLL(str(shared_bin/"cudart64_12.dll"))
plugin = c.CDLL(str(bin_dir/"h3.dll"))
probe = plugin.h3_distance_probe
probe.argtypes = [c.c_void_p]*5+[c.c_size_t]+[c.c_int]*4+[c.c_float]*2+[c.c_void_p]
probe.restype = c.c_int


def check(status):
    if status != 0:
        raise RuntimeError("CUDA error %d" % status)


def main():
    t,h,w,prefix = 3,7,13,157
    rows = t*h*w + prefix
    scratch = 16 << 20
    buffers = []
    try:
        for i, length in enumerate([rows*128*2]*4+[scratch]):
            p = c.c_void_p()
            check(runtime.cudaMalloc(c.byref(p),c.c_size_t(length)))
            buffers.append(p)
            check(runtime.cudaMemset(p, 0x3c+i%3, c.c_size_t(length)))
        result = probe(*buffers, scratch, prefix, t,h,w,15.,2.,None)
        check(runtime.cudaDeviceSynchronize())
        assert result==1, result
    finally:
        for ptr in buffers:
            check(runtime.cudaFree(ptr))
        check(runtime.cudaDeviceReset())
    print("PASS")


if __name__=="__main__":
    main()
