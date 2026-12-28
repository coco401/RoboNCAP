"""Local RoboNCAP asset builder. Requires the exact authorized left hand export."""
from collections import Counter, defaultdict
from pathlib import Path
import csv
import argparse
import hashlib
import os
import shutil
import tempfile
import sys

INDEX = Path(__file__).with_name('asset_inventory.csv')
DIRECTORIES = {'source':'left_hand', 'texture':'left_hand', 'display':'display',
               'intermediate':'display', 'collision':'left_hand_parts'}

def manifest():
    with INDEX.open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    if Counter(r['role'] for r in rows) != Counter(source=1, texture=1, display=1, intermediate=1, collision=128):
        raise ValueError('Incomplete role inventory')
    paths = {}
    for r in rows:
        if not r['file'] or Path(r['file']).name != r['file'] or r['file'] in ('.','..'):
            raise ValueError('Invalid filename')
        paths[Path(DIRECTORIES[r['role']])/r['file']] = r['sha256']
    if len(paths)!=132: raise ValueError('Duplicate asset path')
    return paths

def check(p, digest):
    if not p.is_file() or p.is_symlink():
        raise ValueError('Missing file or unsupported symlink: '+str(p))
    if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
        raise ValueError('SHA256 mismatch: '+str(p))

def verify(root):
    paths = manifest()
    if root.is_symlink(): raise ValueError('Use a real directory')
    for name in DIRECTORIES.values():
        if (root/name).is_symlink():raise ValueError('Use real subdirectories')
    for rel,digest in paths.items(): check(root/rel,digest)
    actual={p.relative_to(root) for p in root.rglob('*') if p.is_file() or p.is_symlink()}
    if actual!=set(paths): raise ValueError('Unexpected files in dedicated asset directory')
    return len(paths)

def parse(path):
    vertices=[];uv=[];normals=[];faces=[]
    for line in path.read_text().splitlines():
        parts=line.split()
        if not parts:continue
        if parts[0]=='v':vertices.append(list(map(float,parts[1:4])))
        elif parts[0]=='vt':uv.append(list(map(float,parts[1:])))
        elif parts[0]=='vn':normals.append(list(map(float,parts[1:4])))
        elif parts[0]=='f':faces.append([[int(x) if x else None for x in token.split('/')] for token in parts[1:]])
    return np.asarray(vertices),uv,normals,faces

def build_extension(source,target):
    raw,uv,_,faces=parse(source);v=np.c_[raw[:,0]+.055,raw[:,2]-.005,-raw[:,1]+.010]
    # The original wrist closing cap uses a single dedicated UV coordinate.
    cap=[f for f in faces if all(c[1]==len(uv) for c in f)]
    kept=[f for f in faces if f not in cap]
    counts=Counter(tuple(sorted((a[0]-1,b[0]-1))) for f in cap for a,b in zip(f,f[1:]+f[:1]))
    boundary=[edge for edge,count in counts.items() if count==1];assert len(boundary)>=8
    neighbors=defaultdict(list)
    for a,b in boundary:neighbors[a].append(b);neighbors[b].append(a)
    assert all(len(n)==2 for n in neighbors.values())
    loop=[min(neighbors)];previous=None
    while True:
        options=[n for n in neighbors[loop[-1]] if n!=previous]
        nextid=options[0]
        if nextid==loop[0]:break
        previous=loop[-1];loop.append(nextid);assert len(loop)<=len(neighbors)
    assert len(loop)==len(neighbors)
    # Order chosen to produce outward winding after closing-cap removal.
    old_directed={(a[0]-1,b[0]-1) for f in kept for a,b in zip(f,f[1:]+f[:1])}
    if (loop[0],loop[1]) in old_directed:loop=list(reversed(loop))
    vertices=v.tolist();tex=[list(t[:2]) for t in uv];triangles=[[c[0]-1 for c in f] for f in kept]
    faceuv=[[c[1]-1 for c in f] for f in kept]
    # Use real boundary skin UVs and preserve the exact original texture.
    boundary_uv={}
    for f in kept:
        for c in f:
            if c[0]-1 in neighbors:boundary_uv.setdefault(c[0]-1,c[1]-1)
    ring0=v[loop];center=np.mean(ring0[:,1:],axis=0)
    angles=np.unwrap(np.arctan2(ring0[:,2]-center[1],ring0[:,1]-center[0]))
    original_ring=loop;last=loop;lastuv=[boundary_uv[i] for i in loop]
    for k in range(1,17):
        u=k/16.;ease=u*u*(3-2*u)
        ring=[];ringuv=[]
        for j,idx in enumerate(loop):
            p=ring0[j].copy();end=np.array([-.170,.002+.024*np.cos(angles[j]),.012+.024*np.sin(angles[j])])
            # Smooth interpolation preserves source boundary and converges to original forearm endpoint.
            p[0]=(1-u)*p[0]+u*end[0]
            p[1:]=(1-ease)*p[1:]+ease*end[1:]
            ring.append(len(vertices));vertices.append(p.tolist())
            ringuv.append(len(tex));tex.append(tex[boundary_uv[idx]].copy())
        for j in range(len(loop)):
            n=(j+1)%len(loop)
            triangles.extend([[last[j],last[n],ring[n]],[last[j],ring[n],ring[j]]])
            faceuv.extend([[lastuv[j],lastuv[n],ringuv[n]],[lastuv[j],ringuv[n],ringuv[j]]])
        last,lastuv=ring,ringuv
    # End cap remains hidden within the unchanged blue sleeve.
    for j in range(1,len(last)-1):triangles.append([last[0],last[j+1],last[j]]);faceuv.append([lastuv[0],lastuv[j+1],lastuv[j]])
    vertices=np.asarray(vertices);normal=np.zeros_like(vertices)
    for f in triangles:
        a,b,c=vertices[f];cross=np.cross(b-a,c-a)
        for i in f:normal[i]+=cross
    lengths=np.linalg.norm(normal,axis=1);assert np.all(lengths>1e-12);normal/=lengths[:,None]
    lines=['# Internal review only; original palm/fingers preserved, original collision stays external.']
    lines+=['v '+' '.join(f'{x:.9f}' for x in p) for p in vertices]
    lines+=['vt '+' '.join(f'{x:.9f}' for x in t) for t in tex]
    lines+=['vn '+' '.join(f'{x:.9f}' for x in n) for n in normal]
    lines+=['s 1']
    lines+=['f '+' '.join(f'{i+1}/{t+1}/{i+1}' for i,t in zip(f,ft)) for f,ft in zip(triangles,faceuv)]
    target.write_text('\n'.join(lines)+'\n', encoding="ascii", newline="\n")


def extend_proximal(source, out):
    count, extended = 0, 0
    lines = []
    for line in source.read_text().splitlines():
        if line.startswith("v "):
            kind, x, y, z = line.split()
            count += 1
            if float(x) < -.10:
                u = (-.10 - float(x)) / .07
                x = f"{float(x) - .12 * u * u:.10f}"
                extended += 1
            line = " ".join((kind, x, y, z))
        # The runtime renderer computes normals on the extended surface.
        if line.startswith("vn "):
            continue
        if line.startswith("f "):
            line = "f " + " ".join(idx.rsplit("/", maxsplit=1)[0].rstrip("/")
                                    if idx.count("/") == 2 else idx for idx in line[2:].split())
        lines.append(line)
    if count != 1034 or extended < 16:
        raise ValueError("review input is not the approved wrist blend")
    out.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    return count, extended



def part_files(mesh, parts):
    # Same edge graph, seed order and vertex inclusion as the benchmark.
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    vertices,_,_,faces=parse(mesh)
    tris=np.array([[c[0]-1 for c in f] for f in faces])
    if vertices.shape!=(778,3) or tris.shape!=(1552,3):
        raise ValueError('Unexpected source topology')
    edges=np.vstack([tris[:,ij] for ij in ([0,1],[1,2],[2,0])])
    i,j=edges.T
    w=np.linalg.norm(vertices[i]-vertices[j],axis=1)
    graph=coo_matrix((np.r_[w,w], (np.r_[i,j],np.r_[j,i])),shape=(len(vertices),)*2).tocsr()
    seeds=[0]
    distance=dijkstra(graph,indices=0)
    for _ in range(127):
        seeds.append(int(np.argmax(distance)))
        distance=np.minimum(distance,dijkstra(graph,indices=seeds[-1]))
    labels=dijkstra(graph,indices=seeds).argmin(axis=0)
    for i in range(128):
        ids=np.unique(tris[(labels[tris]==i).any(axis=1)])
        lines=[f"v {x:.6f} {y:.6f} {z:.6f}\n" for x,y,z in vertices[ids]]
        (parts/f'k128_part{i:02d}.obj').write_bytes(''.join(lines).encode('ascii'))

def install(source, output):
    if output.exists() or output.is_symlink():
        return verify(output)
    if source is None: raise ValueError('Supply --source for a new installation')
    if (source/'left_hand').is_dir(): source=source/'left_hand'
    files=manifest()
    for rel,digest in files.items():
        if rel.parent.name=='left_hand':check(source/rel.name,digest)
    global np
    import numpy as np
    output.parent.mkdir(parents=True,exist_ok=True)
    # Publish only a complete, verified tree on the same volume.
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='.hand-') as tmp:
        root=Path(tmp)/'assets'
        for sub in set(DIRECTORIES.values()):(root/sub).mkdir(parents=True)
        for name in ['left_hand.obj','texture.png']:
            shutil.copyfile(source/name,root/'left_hand'/name)
        mesh=root/'left_hand/left_hand.obj'
        wrist=root/'display/display_only_wrist_blend.obj'
        build_extension(mesh,wrist)
        extend_proximal(wrist,root/'display/review_only_extended_forearm.obj')
        part_files(mesh,root/'left_hand_parts')
        n=verify(root)
        if output.exists() or output.is_symlink():return verify(output)
        root.rename(output)
    return n

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,help='Directory containing authorized left_hand.obj and texture.png')
    parser.add_argument('--output',type=Path,required=True,help='Dedicated asset directory')
    parser.add_argument('--verify-only',action='store_true')
    args=parser.parse_args()
    try:
        n=verify(args.output) if args.verify_only else install(args.source,args.output)
    except (ValueError,OSError,ImportError) as exc:
        sys.exit('Asset setup failed: '+str(exc))
    print(f'Verified {n} files in {args.output.resolve()}')

