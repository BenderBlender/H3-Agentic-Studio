"""Synthesized cues adapted from Multfilm/Cut032/foley.py. No film media required."""
import argparse, json
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d
from scipy.io import wavfile

sr=48000

def add(frame,y,dbv,pan=0,desc='',bank='Gags',src='synth'):
    start=round((frame-first)*sr/fps)
    if start<0 or start+len(y)>len(track):
        raise ValueError(f'Cue at {frame} outside render range, include its decay')
    if np.any(np.abs(pan)>1) or not np.isfinite(dbv):
        raise ValueError('Pan must be within [-1,1], gain finite')
    x=roll(y,dbv)
    pos=np.linspace(*pan,len(y)) if isinstance(pan,(tuple,list)) else pan
    phase=(1+pos)*np.pi/4
    track[start:start+len(x)]+=np.column_stack((np.cos(phase)*x,np.sin(phase)*x))*np.sqrt(2)

def amp(x):return 10**(np.float32(x)/20)
def N(t):return round(t*sr)
def tvec(d):return np.arange(N(d))/sr
def filt(y,f,kind='lowpass',order=2):
    return signal.sosfilt(signal.butter(order,f,btype=kind,fs=sr,output='sos'),y,axis=0)
def band(y,a,b):return filt(y,[a,b],'bandpass')
def unit(y):return y/(np.sqrt(np.mean(y*y))+1e-9)
def noise(d,lo,hi):
    y=band(rng.normal(size=N(d)),lo,hi)
    return unit(y)
def env(t,attack=.002,release=.01):
    return np.sin(np.pi*.5*np.clip(t/attack,0,1))**2*np.sin(np.pi*.5*np.clip((t[-1]-t)/release,0,1))**2
def fade(y,attack=.002,release=.01):
    t=np.arange(len(y))/sr
    return y*env(t,attack,release)
def tone(d,freq,coefs=(1,),vib=0,vibrato=6,shape=0):
    t=tvec(d)
    f=np.interp(t,np.linspace(0,d,len(freq)),freq) if np.ndim(freq) else np.ones_like(t)*freq
    ph=np.cumsum((2*np.pi/sr)*f*(1+vib*np.sin(2*np.pi*vibrato*t)))
    z=sum(g*np.sin(ph*(i+1)) for i,g in enumerate(coefs))
    if shape:z=np.tanh(shape*z)
    return z
def roll(y,level):
    # Match each sound by its loudest 65ms, keep very short attacks in check.
    r=uniform_filter1d(y*y,min(N(.065),len(y)),mode='constant').max()**.5
    return y*amp(level)/max(r,np.max(np.abs(y))*.15,1e-8)
def slide(f,d,fr,level,pan=0,desc='',instrument='flute',atk=.02,rel=.05):
    t=tvec(d)
    h={'flute':(1,.13,.055,.017),'reed':(1,.34,.58,.15,.26,.09,.06,.04),'toot':(1,.86,.41,.26,.23,.13,.11,.08,.04,.03),'bass':(1,.34,.16,.14,.06,.04)}[instrument]
    z=tone(d,fr,h,.012,6)
    z+=noise(d,680,4300)*(.033 if instrument=='flute' else .052)*(.5+np.exp(-24*t))
    add(f,env(t,atk,rel)*z,level,pan,desc)
def impulse(d,hz,partials=(1,2.04,3.5),damping=7,hit=.15,lo=800,hi=6800,bend=0):
    t=tvec(d);z=np.zeros_like(t)
    for j,k in enumerate(partials):
        phi=2*np.pi*hz*k*(t+bend*(1-np.exp(-32*t))/32)
        z+=np.cos(phi+rng.uniform(-.3,.3))*np.exp(-damping*(1+j*.26)*t)/(1+j*.43)
    return fade(z+hit*noise(d,lo,hi)*np.exp(-190*t),.00045,min(.06,d*.36))
def hit(f,hz,lv,pan=0,desc='',kind='wood',d=None,bus='Gags'):
    h,r,dec,nz,lo,hi,b={
        'wood':(.24,(1,1.48,2.54,3.4),29,.78,520,5100,.12),
        'block':(.27,(1,2.23,3.8),22,.28,1300,5200,.1),
        'chime':(1.13,(1,2.01,2.73,3.92,4.53,6.05),4.5,.036,2600,6800,0),
        'tin':(.55,(1,1.51,1.89,2.55,3.74,4.15,5.7),10,.52,630,9200,.01),
        'cowbell':(.37,(1,1.37,2.6,2.85,3.3,4.6),14,.18,1800,6800,.007),
        'bass':(.63,(1,1.71,2.16,3.64),10,.29,150,1700,1.7),
        'pluck':(.55,(1,2.005,3.01,4.06,5.065,6.11),10,.12,310,1650,.09),
        'pop':(.105,(1,1.8,2.36),55,.1,600,2400,-.82),
        'glass':(.73,(1,1.011,2.54,2.49,3.8),6.5,.09,1200,7900,.001)
    }[kind]
    add(f,impulse(d or h,hz,r,dec,nz,lo,hi,b),lv,pan,desc,bus)
def spring(f,d,hz,lv,pan,desc=''):
    t=tvec(d)
    freq=hz*(1+.93*np.exp(-10*t)+.51*np.exp(-t*3.9)*np.cos(2*np.pi*(6.9*t-1.6*t*t)))
    phi=2*np.pi*np.cumsum(freq)/sr
    z=np.sin(phi)+.43*np.sin(phi*2.027)+.2*np.sin(phi*3.22)+.1*np.sin(phi*6.72)
    z=fade(z*np.exp(-4*t/d),.0018,.05)
    add(f,z,lv,pan,desc)
def pop(f,hz,lv,p=0,desc=''):
    t=tvec(.094)
    z=tone(.094,[hz*.43,hz*.83,hz*1.2,hz*1.33],(1,.12,.04))
    add(f,z*np.exp(-t*48)*env(t,.002,.014),lv,p,desc,'Foley')
def bubbles(f,d,count,lo,hi,lv,p1,p2):
    for u in np.sort(rng.uniform(0,d,count)):
        pop(f+u*fps,rng.uniform(lo,hi),lv+rng.uniform(-6,1),rng.uniform(p1,p2))

def render(plan):
    global first, fps, track, rng
    first, fps = plan['start'], plan['fps']
    duration=(plan['end']-first)/fps
    if not (0<duration<=600 and first>=0 and fps>0):
        raise ValueError('Check start, end, fps (max 600 s per stem)')
    track=np.zeros((round(duration*sr),2),dtype=np.float32)
    rng=np.random.default_rng(plan['seed'])
    for e in plan['events']:
        k,f,h,lv,p=e['sound'],e['frame'],e['hz'],e['db'],e['pan']
        if k=='bubbles':
            bubbles(f,e['seconds'],e['count'],*h,lv,*p)
        elif k=='spring':
            spring(f,e['seconds'],h,lv,p)
        elif k=='slide':
            slide(f,e['seconds'],h,lv,p,rel=.1)
        else:
            hit(f,h,lv,p,kind=k)
    peak=np.max(np.abs(track))
    if not 0<peak<1:
        raise ValueError(f'Check levels, peak {peak}')
    return np.rint(track*32767).astype('<i2')

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('plan',type=Path)
    cli.add_argument('wav',type=Path)
    args=cli.parse_args()
    if args.wav.resolve().drive.upper()!='V:' or args.wav.suffix.lower()!='.wav':
        cli.error('Use a new WAV file on V:')
    audio=render(json.loads(args.plan.read_text('utf-8-sig')))
    with args.wav.open('xb') as f:
        wavfile.write(f,sr,audio)
    print('OK',len(audio),'stereo samples at',sr,'Hz')
