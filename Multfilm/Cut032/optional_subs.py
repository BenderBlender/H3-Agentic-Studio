from pathlib import Path
import struct
p=Path('V:/Tela_Output/FromTheDeep_Film_03/Cut032/FromTheDeep_01_vs_032.mp4')
def atoms(f,start,end):
    pos=start
    while pos+8<=end:
        f.seek(pos)
        n,t=struct.unpack('>I4s',f.read(8))
        if n==1:n=int.from_bytes(f.read(8),'big')
        if n==0:n=end-pos
        assert n>=8 and pos+n<=end
        yield t,f.tell(),pos+n
        pos+=n
def children(f,atom,t):
    return [a for a in atoms(f,*atom[1:]) if a[0]==t]
def child(f,atom,t):
    a,=children(f,atom,t)
    return a
with p.open('r+b') as f:
    moov=child(f,(b'',0,p.stat().st_size),b'moov')
    subs=[]
    for tr in children(f,moov,b'trak'):
        h=child(f,child(f,tr,b'mdia'),b'hdlr')
        f.seek(h[1]+8)
        typ=f.read(4)
        tk=child(f,tr,b'tkhd')
        f.seek(tk[1])
        flags=f.read(4)
        print(typ,tk[1],flags)
        if typ in (b'sbtl',b'subt',b'text'):subs.append((tk[1]+3,flags[3]))
    (addr,val),=subs
    assert val in (3,7,1)
    f.seek(addr)
    f.write(bytes([val & ~1]))