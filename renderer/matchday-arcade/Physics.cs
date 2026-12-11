using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;

public static class DerbyPhysics
{
    public const double Ring=393, Radius=51, GoalHalfAngle=.295, GoalBack=469, PostRadius=11;
    public const int Seconds=48, Fps=30;
    public static readonly double GoalFront=Ring*Math.Cos(GoalHalfAngle);
    public static readonly double GoalHalfWidth=Ring*Math.Sin(GoalHalfAngle);
    public static readonly double GoalClearance=GoalHalfWidth-Radius-PostRadius;
    static readonly double GoalAlignment=Math.Cos(GoalHalfAngle);
    const int Hz=240, StepsPerFrame=Hz/Fps;
    const double Wall=Ring-Radius, TopSpeed=568, NetHold=.85;

    public struct Vec
    {
        public readonly double X,Y;
        public Vec(double x,double y) { X=x;Y=y; }
        public static Vec operator +(Vec a,Vec b) { return new Vec(a.X+b.X,a.Y+b.Y); }
        public static Vec operator -(Vec a,Vec b) { return new Vec(a.X-b.X,a.Y-b.Y); }
        public static Vec operator *(Vec v,double d) { return new Vec(v.X*d,v.Y*d); }
        public double Dot(Vec other) { return X*other.X+Y*other.Y; }
        public double Length() { return Math.Sqrt(Dot(this)); }
        public Vec Turn() { return new Vec(-Y,X); }
        public Vec Limit(double cap) { double speed=Length(); return speed>cap?this*(cap/speed):this; }
    }

    struct Token { public Vec P,V; public Play InNet; }
    public sealed class Play
    {
        public string Kind;
        public int Frame,Team;
        public Vec Point;
        public double Force,Forward,Lateral,Entered;
        public double Time { get { return Frame/(double)Fps; } }
    }
    public sealed class Game
    {
        public readonly List<Play> Plays=new List<Play>();
        public readonly List<Play> Goals=new List<Play>();
        public Vec[] HomeTrace,AwayTrace;
        public Play Card;
        public int Seed,BodyHits,WallHits,PostHits;
    }

    public static Vec Unit(double angle) { return new Vec(Math.Cos(angle),Math.Sin(angle)); }
    public static double GoalAngle(double t) { return -.94+.86*t+.125*Math.Sin(.63*t); }
    static double GateSpeed(double t) { return .86+.07875*Math.Cos(.63*t); }
    static double Ease(double t) { t=Math.Max(0,Math.Min(1,t));return t*t*(3-2*t); }
    static double Mix(double a,double b,double f) { return a+(b-a)*f; }
    public static string Clock(double time)
    {
        int m=(int)Math.Floor(time*94/Seconds+1e-9);
        return m>90?"90+"+(m-90)+"′":m+"′";
    }
    static void Serve(Random random,ref Token a,ref Token b)
    {
        double angle=random.NextDouble()*2*Math.PI;
        Vec axis=Unit(angle),cross=axis.Turn();
        a.P=axis*(102+60*random.NextDouble())+cross*(random.NextDouble()*60-30);
        b.P=axis*(-102-74*random.NextDouble())+cross*(random.NextDouble()*60-30);
        a.V=Unit(angle+Math.PI+(random.NextDouble()-.5)*1.35)*(285+110*random.NextDouble());
        b.V=Unit(angle+(random.NextDouble()-.5)*1.27)*(285+110*random.NextDouble());
    }
    static void Restart(Random random,ref Token disc,Token other)
    {
        double angle=random.NextDouble()*2*Math.PI;
        Vec axis=Unit(angle);
        disc.P=axis*112;
        if(other.InNet==null && (disc.P-other.P).Length()<2*Radius+16) disc.P=axis*(-112);
        disc.V=Unit(angle+Math.PI+(random.NextDouble()-.5)*1.45)*(301+115*random.NextDouble());
        disc.InNet=null;
    }
    static void Advance(Random random,ref Token disc,Token other,double t,Vec gate)
    {
        if(disc.InNet!=null) {
            Play goal=disc.InNet;
            double age=t-goal.Entered;
            if(age>=NetHold) {
                Restart(random,ref disc,other);
            } else {
                double step=Ease(age/.22);
                disc.P=gate*Mix(goal.Forward,GoalBack-Radius-2,step)+gate.Turn()*goal.Lateral;
                return;
            }
        }
        disc.P=disc.P+disc.V*(1.0/Hz);
    }
    static void Bodies(Game sim,ref Token a,ref Token b,int frame)
    {
        if(a.InNet!=null||b.InNet!=null) return;
        Vec diff=b.P-a.P;
        double dist=diff.Length(),overlap=Radius*2-dist;
        if(overlap<=0||dist<.001) return;
        Vec normal=diff*(1/dist);
        a.P=a.P-normal*(overlap*.5+.003); b.P=b.P+normal*(overlap*.5+.003);
        double incoming=(b.V-a.V).Dot(normal);
        if(incoming>=0) return;
        double impulse=-incoming+26;
        a.V=(a.V-normal*impulse).Limit(TopSpeed);
        b.V=(b.V+normal*impulse).Limit(TopSpeed);
        sim.BodyHits++;
        sim.Plays.Add(new Play {Kind="clash",Frame=frame,Team=-1,Point=(a.P+b.P)*.5,Force=-incoming});
    }

    public static bool TryGoalCrossing(Vec before,Vec after,Vec priorGate,Vec gate,out double lateral)
    {
        lateral=0;
        double past=before.Dot(priorGate), current=after.Dot(gate);
        if(past>=GoalFront||current<GoalFront) return false;
        double fraction=(GoalFront-past)/(current-past);
        lateral=Mix(before.Dot(priorGate.Turn()),after.Dot(gate.Turn()),fraction);
        return Math.Abs(lateral)<GoalClearance;
    }
    static bool HitPost(Game sim,ref Token disc,Vec post,int team,int frame,double t)
    {
        Vec offset=disc.P-post;
        double distance=offset.Length(), minimum=Radius+PostRadius;
        if(distance>=minimum) return false;
        Vec normal=distance>.001?offset*(1/distance):post*(-1/post.Length());
        disc.P=post+normal*(minimum+.03);
        Vec movingPost=post.Turn()*GateSpeed(t);
        double approach=(disc.V-movingPost).Dot(normal);
        if(approach<0) {
            disc.V=(disc.V-normal*(1.83*approach)).Limit(TopSpeed);
            sim.PostHits++;
            sim.Plays.Add(new Play {Kind="post",Frame=frame,Team=team,Point=post,Force=-approach});
        }
        return true;
    }
    static void Score(Game sim,ref Token disc,int team,int frame,double t,Vec gate,double lateral)
    {
        var goal=new Play {Kind="goal",Frame=frame,Team=team,Point=gate*GoalFront+gate.Turn()*lateral,
            Forward=disc.P.Dot(gate),Lateral=lateral,Entered=t,Force=disc.V.Length()};
        sim.Goals.Add(goal); sim.Plays.Add(goal); disc.InNet=goal;
    }
    static void Boundary(Game sim,ref Token disc,Vec before,int team,int frame,double t,Vec priorGate,Vec gate,Random random)
    {
        if(disc.InNet!=null) return;
        double along=disc.P.Dot(gate);
        if(along>GoalFront-Radius-PostRadius-.08) {
            Vec goalCenter=gate*GoalFront, cross=gate.Turn()*GoalHalfWidth;
            bool touched=HitPost(sim,ref disc,goalCenter+cross,team,frame,t);
            touched=HitPost(sim,ref disc,goalCenter-cross,team,frame,t)||touched;
            double lateral;
            if(!touched&&TryGoalCrossing(before,disc.P,priorGate,gate,out lateral)) {
                Score(sim,ref disc,team,frame,t,gate,lateral);
                return;
            }
            // A clip of a post can separate the discs across the goal plane. Keep the
            // unscored badge on the pitch side so collision correction cannot create a goal.
            along=disc.P.Dot(gate);
            if(along>=GoalFront) {
                disc.P=disc.P-gate*(along-GoalFront+.05);
                double outward=disc.V.Dot(gate);
                if(outward>0) disc.V=disc.V-gate*(1.83*outward);
            }
        }
        double dist=disc.P.Length();
        if(dist<=Wall) return;
        Vec normal=disc.P*(1/dist);
        if(normal.Dot(gate)>GoalAlignment) return;
        double outgoing=disc.V.Dot(normal);
        disc.P=normal*(Wall-.035);
        if(outgoing<=0) return;
        double boost=20+22*random.NextDouble();
        Vec bounce=disc.V-normal*(2*outgoing+boost);
        double spin=GateSpeed(t)*16*(2*random.NextDouble()-1);
        disc.V=(bounce+normal.Turn()*spin).Limit(TopSpeed);
        sim.WallHits++;
        sim.Plays.Add(new Play {Kind="wall",Frame=frame,Team=team,Point=normal*Ring,Force=outgoing});
    }
    public static Game Simulate(int seed,bool capture)
    {
        var sim=new Game {Seed=seed};
        if(capture) {
            sim.HomeTrace=new Vec[Seconds*Fps];
            sim.AwayTrace=new Vec[Seconds*Fps];
        }
        var random=new Random(seed);
        Token a=new Token(), b=new Token();
        Serve(random,ref a,ref b);
        Vec priorGate=Unit(GoalAngle(0));
        int lastTick=(Seconds*Fps-1)*StepsPerFrame;
        for(int i=0;i<=lastTick;i++) {
            double t=i/(double)Hz;
            int f=(i+StepsPerFrame-1)/StepsPerFrame;
            Vec gate=Unit(GoalAngle(t));
            if(i>0) {
                Vec beforeA=a.P,beforeB=b.P;
                Advance(random,ref a,b,t,gate);
                Advance(random,ref b,a,t,gate);
                Bodies(sim,ref a,ref b,f);
                Boundary(sim,ref a,beforeA,0,f,t,priorGate,gate,random);
                Boundary(sim,ref b,beforeB,1,f,t,priorGate,gate,random);
            }
            priorGate=gate;
            if(capture&&i%StepsPerFrame==0) {
                sim.HomeTrace[f]=a.P; sim.AwayTrace[f]=b.P;
            }
        }
        foreach(Play p in sim.Plays) {
            if(p.Kind=="clash"&&p.Time>=12&&p.Time<=43&&p.Force>=175) {
                sim.Card=p;
                break;
            }
        }
        return sim;
    }
    public static void Save(Game game,string work)
    {
        CultureInfo inv=CultureInfo.InvariantCulture;
        using(var output=new StreamWriter(Path.Combine(work,"events.csv"))) {
            output.WriteLine("kind,frame,time,team,x,y,force");
            foreach(Play p in game.Plays) {
                output.WriteLine(String.Format(inv,"{0},{1},{2:F6},{3},{4:F4},{5:F4},{6:F3}",
                    p==game.Card?"card":p.Kind,p.Frame,p.Time,p.Team,p.Point.X,p.Point.Y,p.Force));
                if(p.Kind=="goal"||p==game.Card) Console.WriteLine("{0} {1:F3}s, team {2}, match minute {3}",
                    p==game.Card?"card":p.Kind,p.Time,p.Team,Clock(p.Time));
            }
        }
        int home=game.Goals.FindAll(p=>p.Team==0).Count;
        Console.WriteLine("Final {0}-{1} | {2} goals | {3} badge collisions | {4} wall rebounds | {5} post rebounds",
            home,game.Goals.Count-home,game.Goals.Count,game.BodyHits,game.WallHits,game.PostHits);
    }
}
