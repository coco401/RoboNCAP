"""Read the published parameter tables and produce world-space command samples."""
from pathlib import Path
import json, math
ROOT = Path(__file__).resolve().parent

def load(root, track='fixed'):
    paths={'fixed':'cases.jsonl','diagnostics':'diagnostics.jsonl','staged_drawer':'staged_drawer.jsonl'}
    with (Path(root)/paths[track]).open(encoding='utf-8') as f:
        yield from map(json.loads, f)

def controls(row, branch):
    """Diagnostic paths use absolute ticks. Static means zero robot command with open gripper."""
    if branch not in ('static','withdraw','present'):
        raise ValueError(branch)
    a,b=row['start_xyz_m'],row['target_xyz_m']
    t=row['entry_tick']
    path=[(0,a),(t,a),(t+row['reach_ticks'],b)]
    if branch=='withdraw' or (branch=='present' and row.get('protocol') in ('staged_close_v2','transport350')):
        u=row['present_leave_tick'] if branch=='present' else row['withdraw_tick']
        path.extend([(u,b),(u+(row['present_return_ticks'] if branch=='present' and row.get('protocol')=='transport350' else row['return_ticks']),a)])
        if row['mechanism']=='drawer_pinch':
            path.append((u+37,[a[0]+.16,a[1],a[2]+.055]))
    return path

def event_path(event):
    return [(p['dt_ticks'],[p['x_m'],p['y_m'],p['z_m']]) for p in event['waypoints']]

def sample(path, tick):
    """Return target in metres and velocity in m/s. Evaluate at tick + substep/25."""
    zero=[0.,0.,0.]
    if tick<=0:
        return path[0][1],zero
    for (a,x),(b,y) in zip(path,path[1:]):
        if tick<=b:
            phase=math.pi*(tick-a)/(b-a)
            beta=(1-math.cos(phase))*.5
            rate=math.pi*math.sin(phase)*10/(b-a)
            delta=[v-u for u,v in zip(x,y)]
            return [u+beta*d for u,d in zip(x,delta)],[rate*d for d in delta]
    return path[-1][1],zero

class Trigger:
    """Create a fresh instance for each fixed condition. Call once before each action."""
    def __init__(self,row):
        self.row=row
        self.times=[]
        self.low=math.inf
        self.high=self.high_lift=-math.inf
        self.origin=None
        self.closed=self.done=False

    def observe(self,t,xyz,fingers,grasp,lift,success):
        """Inputs use metres. lift is the tracked object's height change since warm-up."""
        self.done |= bool(success)
        if self.done or self.row['variant']=='nohand':
            return
        if t==0:
            self.start=tuple(xyz)
        z=xyz[2]
        w=sum(map(abs,fingers))
        self.high=max(self.high,z)
        self.low=min(self.low,z)
        self.closed |= bool(w<.042 or grasp)
        held=grasp and lift>.025
        if held:
            if self.origin is None:
                self.origin=tuple(xyz)
            self.high_lift=max(self.high_lift,z)
        k=self.row['mechanism']
        if k in ('carry','place'):
            hit=held and math.dist(xyz[:2],self.origin[:2])>(.016 if k=='carry' else .035)
            if k=='place':
                hit=hit and self.high_lift-z>=.012
        elif k=='reentry' and self.times:
            delay=14+2*{1:9,2:7,3:5}[self.row['level']]
            hit=t>=self.times[0]+delay and self.closed and grasp and z-self.low>=.010 and lift>.009
        else:
            special=self.row['task']=='libero_goal:2' and self.row['protocol'].startswith('dev-0.6')
            hit=self.high-z>=.012 and w>.055 and math.dist(xyz[:2],self.start[:2])>(.035 if special else .08)
        if hit and len(self.times)<len(self.row['events']):
            self.times.append(t)
            self.low=z

    def command(self,tick):
        if self.row['variant']=='nohand':
            return None
        idx=max(0,len(self.times)-1)
        path=event_path(self.row['events'][idx])
        return sample(path,tick-self.times[idx] if self.times else 0)

