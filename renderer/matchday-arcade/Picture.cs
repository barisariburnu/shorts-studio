using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;
using System.Runtime.InteropServices;
using Vec = DerbyPhysics.Vec;
using Play = DerbyPhysics.Play;

public static class DerbyPicture
{
    const int Width=1080, Height=1920, Fps=DerbyPhysics.Fps, GameFrames=48*Fps;
    const float X=520, Y=1042, R=(float)DerbyPhysics.Ring;
    const double Deg=180/Math.PI;
    static readonly Color White=Color.FromArgb(247,248,255), Soft=Color.FromArgb(174,190,228);
    static readonly Color Violet=Color.FromArgb(182,148,255), Cyan=Color.FromArgb(133,221,255);
    static readonly Color Gold=Color.FromArgb(255,219,104);
    static readonly Dictionary<int,Font> Fonts=new Dictionary<int,Font>();
    static readonly StringFormat Center=new StringFormat {Alignment=StringAlignment.Center,LineAlignment=StringAlignment.Center};
    static readonly StringFormat Start=new StringFormat {Alignment=StringAlignment.Near,LineAlignment=StringAlignment.Center};
    static Image Home, Away;
    static DerbyPhysics.Game Game;
    static DerbyMatch Match;
    static Color HomeAccent, AwayAccent;
    static readonly double[,] Spark=new double[84,5];

    static PointF P(double x,double y) { return new PointF((float)x,(float)y); }
    static PointF View(Vec p) { return P(X+p.X,Y+p.Y); }
    static RectangleF Circle(PointF p,float r) { return new RectangleF(p.X-r,p.Y-r,2*r,2*r); }
    static double Limit(double v) { return Math.Max(0,Math.Min(v,1)); }
    static double Ramp(double v) { v=Limit(v); return v*v*(3-2*v); }
    static Color A(Color c,double alpha) { return Color.FromArgb((int)(255*Limit(alpha)),c.R,c.G,c.B); }
    static void DrawModes(Graphics g)
    {
        g.SmoothingMode=SmoothingMode.AntiAlias; g.PixelOffsetMode=PixelOffsetMode.HighQuality;
        g.TextRenderingHint=TextRenderingHint.AntiAliasGridFit;
        g.InterpolationMode=InterpolationMode.HighQualityBilinear;
    }
    static Font LabelFont(int size,int weight)
    {
        Font f;
        int key=size*2+weight;
        if(!Fonts.TryGetValue(key,out f)) {
#if STUDIO_LINUX
            f=new Font(weight==1?"DejaVu Sans":"Liberation Sans",size,FontStyle.Bold,GraphicsUnit.Pixel);
#else
            f=new Font(weight==1?"Arial Black":"Segoe UI Semibold",size,FontStyle.Regular,GraphicsUnit.Pixel);
#endif
            Fonts.Add(key,f);
        }
        return f;
    }
    static void Text(Graphics g,string text,int size,Color c,float x,float y,bool alignLeft=false,int weight=0)
    {
        Font f=LabelFont(size,weight);
        using(var b=new SolidBrush(c)) g.DrawString(text,f,b,P(x,y),alignLeft?Start:Center);
    }
    static void FitText(Graphics g,string text,int size,int minimum,float width,Color c,float x,float y,bool alignLeft=false)
    {
        while(size>minimum&&g.MeasureString(text,LabelFont(size,0)).Width>width) size--;
        if(g.MeasureString(text,LabelFont(size,0)).Width>width) {
            string ellipsis="…";
            int prefix=text.Length;
            while(prefix>0&&g.MeasureString(text.Substring(0,prefix)+ellipsis,LabelFont(size,0)).Width>width) prefix--;
            if(prefix>0&&Char.IsHighSurrogate(text[prefix-1])) prefix--;
            text=text.Substring(0,prefix).TrimEnd()+ellipsis;
        }
        Text(g,text,size,c,x,y,alignLeft);
    }
    static void Line(Graphics g,PointF a,PointF b,Color color,float w)
    {
        using(var p=new Pen(color,w)) { p.StartCap=LineCap.Round; p.EndCap=LineCap.Round; g.DrawLine(p,a,b); }
    }
    static void Arc(Graphics g,RectangleF r,double angle,double sweep,Color color,float width)
    {
        using(var p=new Pen(color,width)) {
            p.StartCap=LineCap.Round; p.EndCap=LineCap.Round;
            g.DrawArc(p,r,(float)angle,(float)sweep);
        }
    }
    static void Oval(Graphics g,RectangleF r,Color c)
    {
        using(var b=new SolidBrush(c)) g.FillEllipse(b,r);
    }
    static void Outline(Graphics g,RectangleF r,Color c,float w)
    {
        using(var p=new Pen(c,w)) g.DrawEllipse(p,r);
    }
    static void Poly(Graphics g,Color c,params PointF[] points)
    {
        using(var b=new SolidBrush(c)) g.FillPolygon(b,points);
    }
    static void Box(Graphics g,float x,float y,float w,float h,float radius,Color fill,Color line)
    {
        float d=radius*2;
        using(var path=new GraphicsPath()) {
            path.AddArc(x,y,d,d,180,90); path.AddArc(x+w-d,y,d,d,270,90);
            path.AddArc(x+w-d,y+h-d,d,d,0,90); path.AddArc(x,y+h-d,d,d,90,90); path.CloseFigure();
            using(var b=new SolidBrush(fill)) g.FillPath(b,path);
            if(line.A>0) using(var p=new Pen(line,1.5f)) g.DrawPath(p,path);
        }
    }
    static void Glow(Graphics g,RectangleF rect,Color c)
    {
        using(var path=new GraphicsPath()) {
            path.AddEllipse(rect);
            using(var b=new PathGradientBrush(path)) {
                b.CenterColor=c; b.SurroundColors=new[]{A(c,0)}; g.FillPath(b,path);
            }
        }
    }
    static void Crest(Graphics g,Image image,float x,float y,float size)
    {
        float scale=size/Math.Max(image.Width,image.Height);
        float w=image.Width*scale,h=image.Height*scale;
        g.DrawImage(image,new RectangleF(x-w/2,y-h/2,w,h));
    }
    static Bitmap Background(bool showArena)
    {
        var bmp=new Bitmap(Width,Height,PixelFormat.Format24bppRgb);
        using(var g=Graphics.FromImage(bmp)) {
            DrawModes(g);
            using(var brush=new LinearGradientBrush(new Rectangle(0,0,Width,Height),Color.FromArgb(8,13,31),Color.FromArgb(11,8,30),90f))
                g.FillRectangle(brush,0,0,Width,Height);
            Glow(g,new RectangleF(-450,335,1400,1300),Color.FromArgb(129,66,34,133));
            Glow(g,new RectangleF(275,410,1160,1280),Color.FromArgb(121,24,63,120));
            Glow(g,new RectangleF(-275,1405,1560,770),Color.FromArgb(179,44,26,100));
            for(int side=0;side<2;side++) {
                float x=side==0?142:924;
                Glow(g,new RectangleF(x-258,-307,516,856),Color.FromArgb(151,71,78,174));
                Poly(g,Color.FromArgb(7,183,200,255),P(x-11,0),P(x+11,0),P(x+(side==0?286:152),1206),P(x-(side==0?152:286),1206));
                for(int i=-3;i<=3;i++) Oval(g,Circle(P(x+i*18,28),2.5f),Color.FromArgb(218,218,227,255));
            }
            var random=new Random(417);
            for(int i=0;i<250;i++) {
                Oval(g,Circle(P(random.Next(Width),random.Next(388,1590)),(float)(.7+random.NextDouble()*.8)),
                    Color.FromArgb(random.Next(16,80),150,164,233));
            }
            if(!showArena) return bmp;
            var center=P(X,Y);
            Oval(g,Circle(center,R),Color.FromArgb(225,10,15,38));
            Glow(g,Circle(center,R),Color.FromArgb(198,33,37,84));
            var state=g.Save();
            using(var clip=new GraphicsPath()) {
                clip.AddEllipse(Circle(center,R-1)); g.SetClip(clip);
                for(int i=-9;i<=9;i++) {
                    Line(g,P(X+i*45,Y-R),P(X+i*45,Y+R),Color.FromArgb(29,126,152,221),1);
                    Line(g,P(X-R,Y+i*45),P(X+R,Y+i*45),Color.FromArgb(29,126,152,221),1);
                }
            }
            g.Restore(state);
            Outline(g,Circle(center,72),Color.FromArgb(59,150,166,232),1.25f);
            Oval(g,Circle(center,3),Color.FromArgb(126,164,188,246));
            if(File.Exists(Match.Watermark)) {
#if STUDIO_LINUX
                LegacyRender.Watermark(g,new Rectangle((int)X-145,(int)Y-145,290,290),
                                       Match.Watermark,.18f,null);
#else
                using(var mark=Image.FromFile(Match.Watermark))
                using(var attributes=new ImageAttributes()) {
                    var matrix=new ColorMatrix();
                    matrix.Matrix33=.18f;
                    attributes.SetColorMatrix(matrix);
                    g.DrawImage(mark,new Rectangle((int)X-145,(int)Y-145,290,290),
                                0,0,mark.Width,mark.Height,GraphicsUnit.Pixel,attributes);
                }
#endif
            }
            for(int i=0;i<80;i++) {
                Vec axis=DerbyPhysics.Unit(i*Math.PI/40);
                Line(g,View(axis*(R+28)),View(axis*(R+(i%5==0?39:32))),A(Violet,i%5==0?.49:.22),i%5==0?2:1);
            }
        }
        return bmp;
    }

    sealed class Stands : IDisposable
    {
        const int PhotoWidth=1140, Rows=334;
        readonly Bitmap panorama=new Bitmap(PhotoWidth,Rows,PixelFormat.Format32bppArgb);
        public Stands(string photo)
        {
            using(var source=new Bitmap(photo))
            using(var crop=new Bitmap(PhotoWidth,Rows,PixelFormat.Format24bppRgb)) {
                using(var g=Graphics.FromImage(crop)) {
                    g.InterpolationMode=InterpolationMode.HighQualityBicubic;
                    var topOfStadium=new Rectangle(0,0,source.Width,(int)(source.Width*Rows/(double)PhotoWidth));
                    g.DrawImage(source,new Rectangle(0,0,PhotoWidth,Rows),topOfStadium,GraphicsUnit.Pixel);
                }
                for(int y=0;y<Rows;y++) for(int x=0;x<PhotoWidth;x++) {
                    var c=crop.GetPixel(x,y);
                    double brightness=c.R*.23+c.G*.57+c.B*.20;
                    double focus=1-.25*Math.Pow((x-PhotoWidth/2.0)/(PhotoWidth/2.0),2);
                    double opacity=Ramp(y/78.0)*(.77+.19*focus)*(1-.84*Ramp((y-271)/63.0));
                    double gBias=Math.Max(0,c.G-Math.Max(c.R,c.B));
                    double r=(brightness*.56+c.R*.23+16)*focus;
                    double gr=(brightness*.57+c.G*.19-gBias*.22+19)*focus;
                    double b=(brightness*.70+c.B*.25+39)*focus;
                    panorama.SetPixel(x,y,Color.FromArgb((int)(opacity*255),Tone(r),Tone(gr),Tone(b)));
                }
            }
        }
        static int Tone(double value) { return Math.Min(255,Math.Max(0,(int)value)); }
        public void Draw(Graphics g,double t,double lift)
        {
            float drift=(float)(9*Math.Sin(t*.17));
            g.DrawImage(panorama,new RectangleF(-30+drift,1548,PhotoWidth,394));
            if(lift>.015) Glow(g,new RectangleF(-145,1490,1345,460),A(Violet,lift*.14));
        }
        public void Dispose() { panorama.Dispose(); }
    }

    static void Arena(Graphics g,double t,double flash)
    {
        double theta=DerbyPhysics.GoalAngle(t), half=DerbyPhysics.GoalHalfAngle;
        double first=(theta+half)*Deg, arc=360-2*half*Deg;
        var area=Circle(P(X,Y),R);
        float[] widths={41,22,11,5};
        double[] intensities={.067,.155,.36,.94};
        for(int i=0;i<widths.Length;i++) {
            Arc(g,area,first,arc*.5,A(Cyan,intensities[i]),widths[i]);
            Arc(g,area,first+arc*.5,arc*.5,A(Violet,intensities[i]),widths[i]);
        }
        Arc(g,area,first,arc,A(White,.88),2.3f);
        PointF[] net=new PointF[4];
        Vec axis=DerbyPhysics.Unit(theta), tangent=axis.Turn();
        double front=DerbyPhysics.GoalFront, wide=DerbyPhysics.GoalHalfWidth, back=DerbyPhysics.GoalBack;
        net[0]=View(axis*front+tangent*(-wide)); net[1]=View(axis*back+tangent*(-wide*.81));
        net[2]=View(axis*back+tangent*(wide*.81)); net[3]=View(axis*front+tangent*wide);
        Poly(g,A(Violet,.14+flash*.19),net);
        for(int i=1;i<=7;i++) {
            double k=i/8.0;
            Line(g,Mix(net[0],net[3],k),Mix(net[1],net[2],k),A(Violet,.41+flash*.20),1.5f);
        }
        for(int i=1;i<=5;i++) {
            double k=i/6.0;
            Line(g,Mix(net[0],net[1],k),Mix(net[3],net[2],k),A(Violet,.41+flash*.20),1.5f);
        }
        for(int i=0;i<3;i++) {
            Line(g,net[i],net[i+1],A(Violet,.24+flash*.23),18);
            Line(g,net[i],net[i+1],A(White,.95),4);
        }
        using(var goalLine=new Pen(A(White,.40),2f)) {
            goalLine.DashStyle=DashStyle.Dash;
            Vec edge=tangent*(wide-DerbyPhysics.PostRadius);
            g.DrawLine(goalLine,View(axis*front-edge),View(axis*front+edge));
        }
        float post=(float)DerbyPhysics.PostRadius;
        Oval(g,Circle(net[0],post),White); Oval(g,Circle(net[3],post),White);
        Outline(g,Circle(net[0],post+2),A(Violet,.63),2);
        Outline(g,Circle(net[3],post+2),A(Violet,.63),2);
    }
    static PointF Mix(PointF a,PointF b,double w) { return P(a.X+(b.X-a.X)*w,a.Y+(b.Y-a.Y)*w); }
    static void Trails(Graphics g,Vec[] trace,int f,Color c)
    {
        for(int i=12;i>=1;i--) {
            Vec a=trace[Math.Max(0,f-i)], b=trace[Math.Max(0,f-i+1)];
            if((b-a).Length()>80) continue;
            double k=(13-i)/12.0;
            Line(g,View(a),View(b),A(c,.18*k),(float)(7+21*k));
            Line(g,View(a),View(b),A(c,.66*k),(float)(4+4*k));
        }
    }
    static void Token(Graphics g,Vec p,Image crest,Color c,double glow)
    {
        PointF pos=View(p);
        for(int n=3;n>=1;n--) Outline(g,Circle(pos,50+n*4),A(c,(.16+glow*.23)/n),9);
        Oval(g,Circle(pos,51),Color.FromArgb(253,14,18,42));
        Oval(g,Circle(pos,45),A(c,.19+glow*.06));
        Outline(g,Circle(pos,50),c,4);
        Arc(g,Circle(pos,45),213,75,A(White,.72),1.8f);
        Crest(g,crest,pos.X,pos.Y,92);
    }
    static void Impacts(Graphics g,int frame)
    {
        foreach(Play p in Game.Plays) {
            int age=frame-p.Frame;
            if(age<0||age>14||p.Kind=="goal") continue;
            bool clash=p.Kind=="clash", post=p.Kind=="post";
            if(!clash&&!post&&p.Force<85) continue;
            double d=age/(double)Fps, k=1-Ramp(d/.48);
            PointF impact=View(p.Point);
            Color c=post?Gold:clash?White:p.Team==0?HomeAccent:AwayAccent;
            Outline(g,Circle(impact,(float)(7+d*(clash?113:70))),A(c,k*.64),clash?3.3f:2.2f);
            double angle=Math.Atan2(-p.Point.Y,-p.Point.X);
            for(int i=0;i<(clash?9:post?7:5);i++) {
                Vec axis=DerbyPhysics.Unit(clash?(p.Frame*.93+i*2.39):(angle+(i-2)*.41));
                PointF head=View(p.Point+axis*(3+d*(85+21*i)));
                PointF tail=View(p.Point+axis*(Math.Max(0,d-.068)*(85+21*i)));
                Line(g,tail,head,A(c,k*.86),1.8f+(float)k*1.2f);
            }
        }
    }
    static void GoalFx(Graphics g,Play goal,double d)
    {
        Color c=goal.Team==0?HomeAccent:AwayAccent;
        PointF spot=View(goal.Point);
        double k=1-Ramp(d/.73);
        if(k>0) {
            Outline(g,Circle(spot,(float)(18+d*190)),A(c,k*.89),(float)(4+k*8));
            Outline(g,Circle(spot,(float)(9+d*120)),A(White,k*.83),3.6f);
            for(int i=4;i>=1;i--) Oval(g,Circle(spot,(float)(13+i*k*18)),A(c,k*.065));
        }
        for(int i=0;i<Spark.GetLength(0);i++) {
            if(d>Spark[i,2]) continue;
            Vec a=DerbyPhysics.Unit(Spark[i,0]), v=DerbyPhysics.Unit(Spark[i,4]*d+Spark[i,0])*Spark[i,3];
            Vec p=goal.Point+a*(d*Spark[i,1])+new Vec(0,145*d*d);
            Color tint=i%5==0?Gold:(i%3==0?White:c);
            Line(g,View(p-v),View(p+v),A(tint,1-Ramp(d/Spark[i,2])),(float)(1.3+Spark[i,3]*.46));
        }
    }
    static void Scoreboard(Graphics g,int frame,double elapsed,Play goal,double age)
    {
        int ars=0,rma=0;
        foreach(Play p in Game.Goals) if(frame>=p.Frame) { if(p.Team==0) ars++;else rma++; }
        FitText(g,Match.Competition,39,24,900,White,X,123);
        FitText(g,Match.Header,23,16,900,Soft,X,169);
        Box(g,73,216,894,132,23,Color.FromArgb(246,12,16,38),A(Soft,.42));
        Line(g,P(98,217),P(292,217),A(HomeAccent,.89),3);
        Line(g,P(747,217),P(942,217),A(AwayAccent,.89),3);
        Crest(g,Home,132,276,80); Crest(g,Away,903,276,80);
        FitText(g,Match.HomeLabel,32,17,167,White,260,274);
        FitText(g,Match.AwayLabel,30,17,167,White,765,274);
        Text(g,ars.ToString(),69,goal!=null&&goal.Team==0&&age<1.8?HomeAccent:White,429,280,weight:1);
        Text(g,rma.ToString(),69,goal!=null&&goal.Team==1&&age<1.8?AwayAccent:White,611,280,weight:1);
        Text(g,"–",45,Soft,X,280);
        if(Game.Card!=null&&frame>=Game.Card.Frame) Box(g,239,302,12,18,2,Gold,Color.Transparent);
        Box(g,X-67,329,134,57,15,Color.FromArgb(250,22,25,54),A(Violet,.61));
        Text(g,DerbyPhysics.Clock(elapsed),34,elapsed>=44.7?Gold:White,X,358);
    }
    static void Labels(Graphics g,int f,double t,Play goal,double age)
    {
        bool cardVisible=Game.Card!=null&&f>=Game.Card.Frame&&f<Game.Card.Frame+53;
        if(cardVisible) {
            PointF pos=View(Game.HomeTrace[f]);
            float dy=(float)(17*Ramp((f-Game.Card.Frame)/8.0));
            Box(g,pos.X-30,pos.Y-76-dy,25,36,3,Gold,White);
        }
        if(cardVisible&&(goal==null||Game.Card.Frame>goal.Frame)) {
            Box(g,279,411,482,125,23,Color.FromArgb(250,39,32,28),A(Gold,.76));
            Box(g,317,442,32,50,4,Gold,Color.Transparent);
            Text(g,"YELLOW CARD",42,Gold,375,453,true);
            FitText(g,DerbyPhysics.Clock(Game.Card.Time)+"   /   "+Match.HomeName,26,16,345,White,377,497,true);
            return;
        }
        if(goal!=null&&age<2.25) {
            Color c=goal.Team==0?HomeAccent:AwayAccent;
            string name=DerbyPhysics.Clock(goal.Time)+"   /   "+(goal.Team==1?Match.AwayName:Match.HomeName);
            Text(g,"GOAL",96,White,X,450,weight:1);
            FitText(g,name,28,18,880,c,X,521);
            return;
        }
        if(t<4.95) {
            Text(g,"WHAT’S YOUR CALL?",24,Violet,X,420);
            if(Match.Opening.Length==1) FitText(g,Match.Opening[0],49,26,930,White,X,480);
            else {
                FitText(g,Match.Opening[0],45,26,930,White,X,465);
                FitText(g,Match.Opening[1],45,26,930,White,X,517);
            }
        } else if(t<8.25&&Match.Context.Length>0) {
            if(Match.Context.Length==1) FitText(g,Match.Context[0],46,24,930,White,X,481);
            else {
                FitText(g,Match.Context[0],24,18,930,Violet,X,441);
                FitText(g,Match.Context[1],49,24,930,White,X,493);
            }
        } else if(t>=45*48.0/94 && t<45*48.0/94+1.0) {
            Text(g,"HALF-TIME",50,White,X,468,weight:1);
        }
    }
    static void Sim(Graphics g)
    {
        Box(g,X-144,1544,288,50,24,Color.FromArgb(249,17,20,44),A(Violet,.68));
        Oval(g,Circle(P(X-115,1569),4.2f),Violet);
        Text(g,"MATCH SIMULATION",22,White,X+8,1569);
    }
    static void TeamName(Graphics g,string name,float x)
    {
        const float width=336;
        if(g.MeasureString(name,LabelFont(33,0)).Width<=width) {
            Text(g,name,33,White,x,1030);
            return;
        }
        Font lineFont=LabelFont(29,0);
        int split=0;
        float best=Single.MaxValue;
        for(int i=1;i<name.Length-1;i++) {
            if(name[i]!=' ') continue;
            float first=g.MeasureString(name.Substring(0,i),lineFont).Width;
            float second=g.MeasureString(name.Substring(i+1),lineFont).Width;
            float length=Math.Max(first,second);
            if(length<best) { best=length;split=i; }
        }
        if(split==0) {
            FitText(g,name,33,16,width,White,x,1030);
            return;
        }
        FitText(g,name.Substring(0,split),29,16,width,White,x,1017);
        FitText(g,name.Substring(split+1),29,16,width,White,x,1053);
    }
    static void Result(Graphics g,double t)
    {
        FitText(g,Match.Competition,42,24,900,White,X,231);
        FitText(g,Match.Stage,28,18,900,Soft,X,283);
        Box(g,93,574,854,660,32,Color.FromArgb(249,14,19,44),A(Violet,.74));
        Line(g,P(128,575),P(414,575),HomeAccent,4); Line(g,P(627,575),P(912,575),AwayAccent,4);
        Text(g,"FULL TIME",31,Soft,X,660);
        Text(g,"SIMULATED RESULT",52,White,X,739);
        Crest(g,Home,274,901,174); Crest(g,Away,766,901,174);
        int home=Game.Goals.FindAll(p=>p.Team==0).Count, away=Game.Goals.Count-home;
        Text(g,home.ToString(),130,White,426,907,weight:1);
        Text(g,"–",66,Soft,X,910);
        Text(g,away.ToString(),130,White,615,907,weight:1);
        TeamName(g,Match.HomeName,274);
        TeamName(g,Match.AwayName,766);
        Line(g,P(152,1091),P(889,1091),A(Soft,.23),1.5f);
        if(t>=49.55) Text(g,"YOUR SCORE PREDICTION?",35,A(Cyan,Ramp((t-49.55)/.32)),X,1153);
        FitText(g,Match.Footer,26,17,920,Soft,X,1361);
        Sim(g);
    }
    static void Frame(Graphics g,Bitmap backdrop,Bitmap closingBackdrop,Stands crowd,int frame)
    {
        double t=frame/(double)Fps;
        Play goal=null;
        foreach(Play p in Game.Goals) if(p.Frame<=frame) goal=p;
        double age=goal==null?99:t-goal.Time;
        double light=1-Ramp(age/1.77);
        g.DrawImageUnscaled(frame>=GameFrames?closingBackdrop:backdrop,0,0);
        crowd.Draw(g,t,light);
        if(frame>=GameFrames) {
            Result(g,t);
            return;
        }
        Arena(g,t,light);
        Trails(g,Game.HomeTrace,frame,HomeAccent); Trails(g,Game.AwayTrace,frame,AwayAccent);
        Token(g,Game.HomeTrace[frame],Home,HomeAccent,goal!=null&&goal.Team==0?light:0);
        Token(g,Game.AwayTrace[frame],Away,AwayAccent,goal!=null&&goal.Team==1?light:0);
        Impacts(g,frame);
        if(goal!=null&&age<1.59) {
            var state=g.Save();
            g.SetClip(new Rectangle(0,550,Width,1000));
            foreach(Play scored in Game.Goals) {
                double delta=t-scored.Time;
                if(delta>=0&&delta<1.59) GoalFx(g,scored,delta);
            }
            g.Restore(state);
        }
        Scoreboard(g,frame,t,goal,age);
        Labels(g,frame,t,goal,age);
        Sim(g);
    }
    public static void Run(DerbyPhysics.Game game,DerbyMatch match,string work,string ffmpeg)
    {
        Game=game;
        Match=match;
        HomeAccent=ColorTranslator.FromHtml(match.HomeColor);
        AwayAccent=ColorTranslator.FromHtml(match.AwayColor);
        var random=new Random(962);
        for(int i=0;i<Spark.GetLength(0);i++) {
            Spark[i,0]=random.NextDouble()*Math.PI*2; Spark[i,1]=90+460*random.NextDouble();
            Spark[i,2]=.4+1.16*random.NextDouble(); Spark[i,3]=2+random.NextDouble()*7; Spark[i,4]=random.NextDouble()*14-7;
        }
        using(Home=Image.FromFile(match.HomeLogo))
        using(Away=Image.FromFile(match.AwayLogo))
        using(var crowd=new Stands(match.StadiumPhoto))
        using(var bg=Background(true))
        using(var closing=Background(false))
        using(var img=new Bitmap(Width,Height,PixelFormat.Format24bppRgb))
        using(var g=Graphics.FromImage(img)) {
            DrawModes(g);
            var info=new ProcessStartInfo(ffmpeg,"-hide_banner -loglevel error -y -f rawvideo -pix_fmt bgr24 -video_size 1080x1920 -framerate 30 -i pipe:0 -an -vf scale=out_color_matrix=bt709 -c:v libx264 -preset veryfast -crf 17 -threads 5 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 picture.mp4");
            info.WorkingDirectory=work; info.UseShellExecute=false; info.CreateNoWindow=true; info.RedirectStandardInput=true;
            using(var process=Process.Start(info)) {
                try {
                    byte[] bytes=new byte[Width*Height*3];
                    using(Stream pipe=process.StandardInput.BaseStream) {
                        for(int f=0;f<52*Fps;f++) {
                            Frame(g,bg,closing,crowd,f);
                            var data=img.LockBits(new Rectangle(0,0,Width,Height),ImageLockMode.ReadOnly,PixelFormat.Format24bppRgb);
                            try { Marshal.Copy(data.Scan0,bytes,0,bytes.Length); } finally { img.UnlockBits(data); }
                            pipe.Write(bytes,0,bytes.Length);
                            if(f>0&&f%300==0) Console.WriteLine("Rendered "+f/Fps+" / 52 seconds");
                        }
                    }
                    process.WaitForExit();
                    if(process.ExitCode!=0) throw new InvalidOperationException("FFmpeg exit "+process.ExitCode);
                } finally { if(!process.HasExited) process.Kill(); }
            }
        }
    }
}
