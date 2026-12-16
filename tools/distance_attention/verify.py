"""Exercise the real dense CUDA path. The oracle applies YC v3 distances only inside the target block."""
import ctypes as C
import os
from pathlib import Path
import sys
import torch

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT/"work/distance_attention/bin"
dll_dir = os.add_dll_directory(str(BIN))
shared_dir = os.add_dll_directory(str(ROOT/"bin"))
dll = C.CDLL(str(BIN/"h3.dll"))
probe = dll.h3_distance_probe
probe.argtypes = [C.c_void_p]*5+[C.c_size_t]+[C.c_int]*4+[C.c_float]*2+[C.c_void_p]
probe.restype = C.c_int
torch.manual_seed(24107)
torch.backends.cuda.matmul.allow_tf32 = False
work = torch.empty(256 << 20, dtype=torch.uint8, device="cuda")


def compare(prefix, t, h, w, mode, strength, tw):
    rows = t*h*w + prefix
    shape = (rows,128)
    def sample():
        return torch.randn(shape,device="cuda",dtype=torch.bfloat16)
    q,k,v = sample(),sample(),sample()
    if mode=="constant":
        q.fill_(0.1)
        k.fill_(0.3)
        v.copy_((torch.arange(rows,device="cuda")[:,None] % 128 == torch.arange(128,device="cuda")).float())
    elif mode=="heavy":
        q[:,::17] *= 3
        k[:,::13] *= 3
        v[:,::11] *= 5
    def native(scale):
        out = torch.empty_like(q)
        status = probe(*[a.data_ptr() for a in (q,k,v,out,work)],work.numel(),prefix,t,h,w,scale,tw,torch.cuda.current_stream().cuda_stream)
        torch.cuda.synchronize()
        assert status == int(scale!=0),status
        assert torch.isfinite(out).all()
        return out.float()
    off = native(0)
    on = native(strength)
    assert torch.equal(off[:prefix],on[:prefix]),"non-video queries changed"
    assert torch.equal(on,native(strength)),"non-deterministic"
    xyz = torch.stack(torch.meshgrid(*(torch.arange(n,device="cuda") for n in (t,h,w)),indexing="ij"),-1).view(-1,3).float()
    xyz[:,0] *= tw
    ids = torch.linspace(0,t*h*w-1,min(63,t*h*w),device="cuda").round().long()
    logits = (q[ids+prefix].float()@k.float().T) / (128**.5)
    baseline = logits.softmax(-1)@v.float()
    delta = (xyz[ids,None,:] - xyz[None,:,:]).square().sum(-1).sqrt()
    logits[:,prefix:] -= delta / strength
    ref = logits.softmax(-1)@v.float()
    actual = on[ids+prefix]
    rmse=lambda x: x.square().mean().sqrt().item()
    err,signal,base_err=rmse(actual-ref),rmse(baseline-ref),rmse(off[ids+prefix]-baseline)
    print(f"{mode} grid={t}x{h}x{w} prefix={prefix} scale={strength} time={tw} masked_rmse={err:.7g} baseline_rmse={base_err:.7g} effect={signal:.7g} prefix_bit_exact=yes",flush=True)
    assert err<signal*.5 and rmse((actual-off[ids+prefix])-(ref-baseline)) < signal*.45


if __name__=="__main__":
    for args in [(15,3,7,13,"constant",1.,3.),(29,4,11,13,"normal",15.,2.),(81,6,11,16,"heavy",2.,3.)]:
        compare(*args)
    if "--small" not in sys.argv:
        compare(1537,72,18,42,"normal",15.,2.)
        compare(9121,37,36,84,"normal",15.,2.)
    print("PASS")
