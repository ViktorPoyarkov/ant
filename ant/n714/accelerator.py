"""Run the pinned C++ engine locally or through a WSL subprocess with a binary pipe."""
import ctypes
from os import name as os_name, path
from pathlib import Path
from struct import Struct
import subprocess
import sys

N=2048
TAPE=57*N
LOG=28*N
STATES=124*16*32
HEADER=Struct("<BhB")
TRIGGER=Struct("<H")


def read_exact(stream, n):
    data=stream.read(n)
    if len(data)!=n:
        raise RuntimeError("accelerator pipe ended in the middle of a record")
    return data


def load(filename):
    lib=ctypes.CDLL(str(filename))
    lib.simulate.argtypes=(ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_int,ctypes.c_void_p,ctypes.c_void_p)
    lib.simulate.restype=ctypes.c_int
    return lib


def wire_path(filename):
    drive,rest=path.splitdrive(str(Path(filename).resolve()))
    if len(drive)!=2 or drive[1]!=":":
        raise ValueError("WSL accelerator uses a local Windows drive path")
    return "/mnt/"+drive[0].lower()+rest.replace("\\","/")


class Bridge:
    def __init__(self, filename):
        from .reference import modules
        if os_name!="nt":
            raise ValueError("the WSL accelerator bridge is for Windows")
        self.policy=modules()[0].MODES
        self.last=None
        self.proc=subprocess.Popen(["wsl.exe","-d","Ubuntu","--exec","python3","-B",wire_path(__file__),wire_path(filename)],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)


    def execute(self,tape,mode,forced=None,fork=-1,disable=0):
        if self.last is not tape:
            self.proc.stdin.write(b"T"+tape)
            self.last=tape
        if forced is None:
            forced=bytes(N)
        self.proc.stdin.write(b"R"+HEADER.pack(self.policy[mode],fork,disable)+forced)
        self.proc.stdin.flush()
        t,=TRIGGER.unpack(read_exact(self.proc.stdout,TRIGGER.size))
        return read_exact(self.proc.stdout,LOG),read_exact(self.proc.stdout,STATES),t


def serve(filename):
    lib=load(filename)
    inp,out=sys.stdin.buffer,sys.stdout.buffer
    tape=None
    while True:
        command=inp.read(1)
        if not command:
            return
        if command==b"T":
            tape=read_exact(inp,TAPE)
            continue
        if command!=b"R" or tape is None:
            raise ValueError("accelerator request order")
        mode,fork,disable=HEADER.unpack(read_exact(inp,HEADER.size))
        forced=read_exact(inp,N)
        journal=ctypes.create_string_buffer(LOG)
        states=ctypes.create_string_buffer(STATES)
        t=lib.simulate(tape,mode,forced,fork,disable,journal,states)
        out.write(TRIGGER.pack(t))
        out.write(journal.raw)
        out.write(states.raw)
        out.flush()


if __name__=="__main__":
    serve(sys.argv[1])
