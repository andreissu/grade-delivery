"""Render the Grade Delivery icon without external libraries."""
import math, struct, zlib
from pathlib import Path

def png(size, updater=False):
    def rounded(x,y,l,t,r,b,rad):
        return math.hypot(max(l+rad-x,0,x-r+rad),max(t+rad-y,0,y-b+rad))<=rad
    def segment(x,y,a,b,c,d):
        v=((x-a)*(c-a)+(y-b)*(d-b))/((c-a)**2+(d-b)**2)
        v=max(0,min(1,v))
        return math.hypot(x-a-v*(c-a),y-b-v*(d-b))
    def pixel(x,y):
        if not rounded(x,y,.06,.045,.94,.925,.20):
            return (0,0,0,0)
        q=max(0,min(1,y))
        color=(int(49-29*q),int(113-55*q),int(84-38*q),255)
        if rounded(x,y,.24,.31,.76,.69,.07):
            color=(245,246,236,255)
            if min(segment(x,y,.25,.36,.50,.53),segment(x,y,.50,.53,.75,.36))<.011:
                color=(127,161,142,255)
        if math.hypot(x-.72,y-.67)<.145:
            color=(207,235,207,255)
            if updater:
                dx,dy=x-.72,y-.67
                angle=math.atan2(dy,dx)
                if (.061<math.hypot(dx,dy)<.082 and -2.7<angle<2.1) or min(segment(x,y,.784,.604,.79,.662),segment(x,y,.79,.662,.734,.645))<.011:
                    color=(27,83,60,255)
            elif min(segment(x,y,.655,.67,.70,.714),segment(x,y,.70,.714,.785,.625))<.016:
                color=(27,83,60,255)
        return color
    raw=bytearray()
    for j in range(size):
        raw.append(0)
        for i in range(size):
            samples=[pixel((i+a)/size,(j+b)/size) for a,b in ((.25,.25),(.75,.25),(.25,.75),(.75,.75))]
            raw.extend(round(sum(s[k] for s in samples)/4) for k in range(4))
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",size,size,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b"")

def build(folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    for name,update in (("GradeDelivery",False),("GradeUpdater",True)):
        parts=[]
        for size,kind in ((128,b"ic07"),(256,b"ic08"),(512,b"ic09")):
            data=png(size,update)
            parts.append(kind+struct.pack(">I",len(data)+8)+data)
        body=b"".join(parts)
        (folder/(name+".icns")).write_bytes(b"icns"+struct.pack(">I",len(body)+8)+body)
        (folder/(name+".png")).write_bytes(png(128,update))
if __name__=="__main__":
    import sys
    build(sys.argv[1])
