"""Generate closed ASCII STL assemblies (metres) + OpenSCAD source (mm).
Use nominal dimensions for a stand-alone study. Not a homologated geometry.
"""
import math as m,csv,json
from pathlib import Path
ROOT=Path(__file__).parent
# name, chord, span, leading edge x, z, camber, thickness
PARTS=[('front_main',.30,1.78,0,.18,.03,.12),
       ('front_flap',.14,1.62,.315,.245,.04,.11),
       ('rear_main',.32,1.01,3.60,.77,.04,.13),
       ('rear_flap',.155,.97,3.94,.87,.04,.12)]
MODES={'straight':[3,5,5,8],'balanced':[3,13,5,17],'corner':[3,22,5,28]}
def profile(c,cam,thick,n=60):
    # Closed TE thickness and smooth parabolic negative camber.
    x=[(1-m.cos(m.pi*i/n))/2 for i in range(n+1)]
    def point(u,s):
        z=5*thick*(.2969*m.sqrt(u)-.126*u-.3516*u**2+.2843*u**3-.1036*u**4)
        return c*u,c*(-4*cam*u*(1-u)+s*z)
    return [point(u,1) for u in x]+[point(u,-1) for u in x[-2:0:-1]]
def sub(a,b):return [i-j for i,j in zip(a,b)]
def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def mesh(part,angle):
    name,c,s,x,z,cam,t=part
    co=m.cos(m.radians(angle));si=m.sin(m.radians(angle))
    v=[(x+u*co-w*si,y,z+u*si+w*co) for y in [-s/2,s/2] for u,w in profile(c,cam,t)]
    n=len(v)//2
    faces=[]
    for i in range(n):
        j=(i+1)%n
        faces.extend([(i,j,j+n),(i,j+n,i+n)])
    for i in range(n//2):
        # Match upper and lower chord stations, skipping degenerate endpoints.
        a,b,u,w=i,i+1,(-i)%n,(-i-1)%n
        for tri in [(a,w,b),(a,u,w)]:
            if len(set(tri))==3:
                faces.extend([tri,tuple(k+n for k in reversed(tri))])
    return v,faces
def stl(mode,angles):
    with (ROOT/(mode+'.stl')).open('w') as out:
        for part,angle in zip(PARTS,angles):
            v,f=mesh(part,angle)
            out.write('solid '+part[0]+'\n')
            for a,b,c in f:
                p,q,r=v[a],v[b],v[c]
                normal=cross(sub(q,p),sub(r,p));length=m.sqrt(sum(k*k for k in normal))
                out.write('facet normal %.9g %.9g %.9g\n outer loop\n'%tuple(k/length for k in normal))
                for point in (p,q,r):out.write(' vertex %.10g %.10g %.10g\n'%point)
                out.write(' endloop\nendfacet\n')
            out.write('endsolid '+part[0]+'\n')
def main():
    for mode,angles in MODES.items():stl(mode,angles)
    with (ROOT/'wings.scad').open('w') as f:
        f.write('// mm. Degrees from horizontal. Positive raises trailing edge.\n')
        for part,angle in zip(PARTS,MODES['balanced']):f.write(f'{part[0]} = {angle};\n')
        for part in PARTS:
            name,c,s,x,z,cam,t=part
            pts=[[round(1000*u,6),round(1000*w,6)] for u,w in profile(c,cam,t)]
            f.write(f'translate([{x*1000},0,{z*1000}]) rotate([0,-{name},0]) rotate([90,0,0]) linear_extrude(height={s*1000},center=true) polygon({json.dumps(pts)});\n')
            with (ROOT/(name+'_curve_mm.txt')).open('w') as curve:
                for u,w in pts+[pts[0]]:curve.write(f'{u}\t0\t{w}\n')
    with (ROOT/'cfd_plan.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow('mode front_flap_deg rear_flap_deg speed_ms yaw_deg mesh rho_kgm3 Sref_m2 Fx_N Fz_N My_Nm'.split())
        for mode,angles in MODES.items():
            for speed in [40,60,80]:
                for yaw in [0,3]:
                    for level in ['coarse','medium','fine']:
                        w.writerow([mode,angles[1],angles[3],speed,yaw,level,1.20,1.5,'','',''])
if __name__=='__main__':main()
