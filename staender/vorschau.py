import sys, math, numpy as np, trimesh
from PIL import Image
def render(m, elev, azim, W, H, dens, col, crop=None, licht=(-0.5,0.6,0.62)):
    a,e=math.radians(azim),math.radians(elev)
    fwd=np.array([math.cos(e)*math.cos(a),math.cos(e)*math.sin(a),math.sin(e)])
    right=np.cross([0,0,1],fwd); right/=np.linalg.norm(right); up=np.cross(fwd,right); R=np.stack([right,up,fwd])
    n=int(m.area/dens**2); p,fi=m.sample(n,return_index=True)
    P=p@R.T; Nn=m.face_normals[fi]@R.T; k=Nn[:,2]>0; P,Nn=P[k],Nn[k]
    lo,hi=P[:,:2].min(0),P[:,:2].max(0)
    if crop is not None:
        a0,b0=lo.copy(),hi.copy(); lo=a0+(b0-a0)*np.array(crop[0]); hi=a0+(b0-a0)*np.array(crop[1])
    s=min(W/(hi[0]-lo[0]),H/(hi[1]-lo[1]))
    x=((P[:,0]-lo[0])*s).astype(int); y=(H-1-(P[:,1]-lo[1])*s).astype(int)
    ok=(x>=0)&(x<W-1)&(y>=0)&(y<H-1); x,y,P,Nn=x[ok],y[ok],P[ok],Nn[ok]
    L=np.array(licht); L/=np.linalg.norm(L); hv=L+np.array([0,0,1]); hv/=np.linalg.norm(hv)
    sh=np.array(col)*(0.22+0.78*np.clip(Nn@L,0,1))[:,None]+0.30*(np.clip(Nn@hv,0,1)**25)[:,None]
    o=np.argsort(P[:,2]); img=np.full((H,W,3),0.96)
    for dx in (0,1):
        for dy in (0,1): img[y[o]+dy,x[o]+dx]=np.clip(sh[o],0,1)
    return Image.fromarray((img*255).astype(np.uint8))
if __name__ == "__main__":
    t=trimesh.load(sys.argv[1]); name=sys.argv[2]
    col=[0.30,0.31,0.33]
    render(t,30,70,1400,760,0.05,col).save(f"{name}.png")
    render(t,38,90,1400,760,0.02,col,crop=((0.30,0.15),(0.62,0.62))).save(f"{name}_nah.png")
