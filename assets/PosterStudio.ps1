param(
    [ValidateNotNullOrEmpty()][string]$Title = 'PosterStudio - Offscreen Demo',
    [ValidateRange(1,3600)][int]$TimeoutSeconds = 300
)
$ErrorActionPreference = 'Stop'
Add-Type -ReferencedAssemblies System.Windows.Forms,System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Runtime.InteropServices;
using System.Windows.Forms;

public sealed class PosterStudio : Form {
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    const int X0 = -20000, Y0 = -20000, W = 1280, H = 720;
    const int Ink = 0xF2F2F4, Muted = 0xAAAAB3, Accent = 0xBEAEFF, Edge = 0x3C3D43;
    const int Panel = 0x232428, Paper = 0xFFFBEF;
    const string UI = "Segoe UI", Bold = "Segoe UI Semibold";
    readonly Timer lifetime = new Timer();
    readonly Bitmap screen = new Bitmap(W,H);
    readonly Bitmap poster = new Bitmap(774,516);
    readonly Bitmap[] thumbnails = new Bitmap[4];
    int thumbnailPalette = -1;
    int palette, variation, pressed = -1, hover = -1;
    bool letters = true, border = true, preview;
    readonly string[] names = { "Golden hour", "Blue hour", "Alpine mist" };
    // Sky, horizon, sun, far hills, sea, near hills, headland, foreground.
    readonly int[][] inks = {
        new [] {0xF06C47,0xFFCF85,0xFFF1BD,0xDC6B47,0xF79960,0xA34D40,0x512F39,0x192F34},
        new [] {0x182F6B,0xF1A5A4,0xFFF2D9,0x8870A0,0x8476B7,0x514C87,0x283666,0x101E40},
        new [] {0x60B3AC,0xF6EAC6,0xFFF7D7,0x83B49F,0x98C9BA,0x407F7C,0x17595A,0x0E353B}
    };

    public static void Run(string title, int seconds) {
        IntPtr old = SetThreadDpiAwarenessContext(new IntPtr(-4));
        if (old == IntPtr.Zero) throw new InvalidOperationException("Cannot enable DPI awareness.");
        try {
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            using (var window = new PosterStudio(title,seconds)) Application.Run(window);
        } finally { SetThreadDpiAwarenessContext(old); }
    }
    PosterStudio(string title, int seconds) {
        AutoScaleMode = AutoScaleMode.None;
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        StartPosition = FormStartPosition.Manual;
        Bounds = new Rectangle(X0,Y0,W,H);
        Text = title;
        lifetime.Interval = seconds*1000;
        lifetime.Tick += delegate { Close(); };
        DrawPoster();
        Compose();
        lifetime.Start();
    }
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get {
            CreateParams cp = base.CreateParams;
            cp.Style = (cp.Style & ~0x00CF0000) | unchecked((int)0x80000000);
            cp.ExStyle = (cp.ExStyle & ~0x00040300) | 0x08000080; // WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            cp.X = X0; cp.Y = Y0;
            return cp;
        }
    }
    protected override void OnPaint(PaintEventArgs e) { e.Graphics.DrawImageUnscaled(screen,0,0); }
    protected override void Dispose(bool disposing) {
        if (disposing) {
            lifetime.Dispose();
            screen.Dispose();
            poster.Dispose();
            foreach(var thumb in thumbnails) if (thumb!=null) thumb.Dispose();
        }
        base.Dispose(disposing);
    }
    protected override void WndProc(ref Message m) {
        switch (m.Msg) {
            case 0x46: // Keep all window placement strictly offscreen, including DPI adjustments.
                Marshal.WriteInt32(m.LParam,2*IntPtr.Size, X0);
                Marshal.WriteInt32(m.LParam,2*IntPtr.Size+4, Y0);
                break;
            case 0x21: m.Result = (IntPtr)3; return; // MA_NOACTIVATE
            case 0x317: case 0x318: // WM_PRINT, WM_PRINTCLIENT
                if (m.WParam != IntPtr.Zero)
                    using (Graphics g = Graphics.FromHdc(m.WParam)) g.DrawImageUnscaled(screen,0,0);
                m.Result = (IntPtr)1; return;
            case 0x200: case 0x201: case 0x202: // Never capture or move the real pointer.
                int xy = (int)m.LParam.ToInt64();
                int hit = Hit((short)xy,(short)(xy >> 16));
                if (m.Msg == 0x200 && hover == hit) return;
                hover = hit;
                if (m.Msg == 0x201) pressed = hit;
                if (m.Msg == 0x202) {
                    if (hit >= 0 && pressed == hit) ClickAt(hit);
                    pressed = -1;
                }
                Compose(); Invalidate(); return;
        }
        base.WndProc(ref m);
    }
    static bool Inside(int x,int y,int cx,int cy,int hw,int hh) {
        return Math.Abs(x-cx) <= hw && Math.Abs(y-cy) <= hh;
    }
    int Hit(int x,int y) {
        if (Inside(x,y,1188,36,62,22)) return 7;
        if (preview) return -1;
        if (Inside(x,y,1213,108,40,18)) return 6;
        for (int i=0;i<4;i++) if(Inside(x,y,979+78*i,157,36,26)) return 8+i;
        for (int i=0;i<3;i++) if (Inside(x,y,1097,249+59*i,154,23)) return i;
        if (Inside(x,y,1097,482,153,26)) return 3;
        if (Inside(x,y,1097,536,153,24)) return 4;
        if (Inside(x,y,1097,636,154,24)) return 5;
        return -1;
    }
    void ClickAt(int id) {
        if (id == 7) { preview = !preview; return; }
        if (id >= 8) variation = id-8;
        if (id < 3) palette = id;
        if (id == 3) letters = !letters;
        if (id == 4) border = !border;
        if (id == 5) variation = (variation+1)%4;
        if (id == 6) { variation = palette = 0; letters = border = true; }
        DrawPoster();
    }

    static Color C(int rgb, int alpha=255) { return Color.FromArgb(alpha,Color.FromArgb(rgb)); }
    static void Box(Graphics g,int rgb,float x,float y,float w,float h,int a=255) {
        using (var b = new SolidBrush(C(rgb,a))) g.FillRectangle(b,x,y,w,h);
    }
    static void Dot(Graphics g,int rgb,float x,float y,float r,int a=255) {
        using (var b = new SolidBrush(C(rgb,a))) g.FillEllipse(b,x-r,y-r,2*r,2*r);
    }
    static void Line(Graphics g,int rgb,float w,float x,float y,float u,float v,int a=255) {
        using (var p = new Pen(C(rgb,a),w)) {
            p.StartCap = p.EndCap = LineCap.Round;
            g.DrawLine(p,x,y,u,v);
        }
    }
    static void Round(Graphics g,int rgb,int x,int y,int w,int h,int r,int stroke=-1,float weight=1) {
        int d = r*2;
        using (var path = new GraphicsPath()) {
            path.AddArc(x,y,d,d,180,90); path.AddArc(x+w-d,y,d,d,270,90);
            path.AddArc(x+w-d,y+h-d,d,d,0,90); path.AddArc(x,y+h-d,d,d,90,90);
            path.CloseFigure();
            using (var b = new SolidBrush(C(rgb))) g.FillPath(b,path);
            if (stroke >= 0) using (var p = new Pen(C(stroke),weight)) g.DrawPath(p,path);
        }
    }
    static void Label(Graphics g,string text,float x,float y,float size,int rgb,string family=UI) {
        using (var f = new Font(family,size,FontStyle.Regular,GraphicsUnit.Pixel))
        using (var b = new SolidBrush(C(rgb)))
        using (var fmt = new StringFormat(StringFormat.GenericTypographic)) {
            fmt.LineAlignment = StringAlignment.Center;
            g.DrawString(text,f,b,new PointF(x,y),fmt);
        }
    }
    static void Gradient(Graphics g,int y,int end,int top,int bottom) {
        using (var b = new LinearGradientBrush(new Point(0,y),new Point(0,end),C(top),C(bottom)))
            g.FillRectangle(b,0,y,774,end-y);
    }
    static PointF[] Ridge(Graphics g,int rgb,int seed,int roughness,params int[] heights) {
        // Interpolate coastline knots, then add deterministic weathering at several scales.
        var pts = new PointF[778];
        var r = new Random(seed);
        double noise = 0;
        for (int x=0;x<=774;x++) {
            double t = x*(heights.Length-1)/774.0;
            int k = Math.Min((int)t,heights.Length-2);
            noise = noise*.84 + r.NextDouble()-.5;
            double y = heights[k]+(heights[k+1]-heights[k])*(t-k);
            y += roughness*(noise*.60 + Math.Sin(x*.048+seed)*.82 + Math.Sin(x*.119-seed)*.28);
            pts[x] = new PointF(x,(float)y);
        }
        pts[775] = new PointF(774,518); pts[776] = new PointF(0,518); pts[777] = pts[0];
        using (var b = new SolidBrush(C(rgb))) g.FillPolygon(b,pts);
        return pts;
    }
    static void Fir(Graphics g,Random r,int rgb,float x,float y,float h) {
        using (var b = new SolidBrush(C(rgb))) {
            int n = (int)Math.Max(20,h*.9);
            var pts = new PointF[n*2];
            for (int k=0;k<n;k++) {
                float t = (float)k/(n-1), width = h*(.004f+t*.097f)*(k%2==0 ? .62f : 1);
                float dy = (float)Math.Sin(k*.72)*width*.28f;
                pts[k] = new PointF(x-width*(float)(.5+r.NextDouble()*.8), y-h+t*h+dy);
                pts[2*n-1-k] = new PointF(x+width*(float)(.5+r.NextDouble()*.8),y-h+t*h-dy);
            }
            g.FillPolygon(b,pts);
        }
    }
    void DrawPoster() {
        if (thumbnailPalette != palette) {
            int selected = variation;
            for(int i=0;i<thumbnails.Length;i++) {
                variation=i;
                PaintLandscape(false);
                if(thumbnails[i]==null) thumbnails[i]=new Bitmap(66,44);
                using(var g=Graphics.FromImage(thumbnails[i])) {
                    g.InterpolationMode=InterpolationMode.HighQualityBicubic;
                    g.DrawImage(poster,0,0,66,44);
                }
            }
            variation=selected;
            thumbnailPalette=palette;
        }
        PaintLandscape(true);
    }

    void PaintLandscape(bool finish) {
        int[] p = inks[palette];
        int seed = 33+variation*17, sx = new[]{516,298,575,381}[variation];
        int sy = new[]{157,132,175,158}[variation];
        var r = new Random(seed);
        using (var g = Graphics.FromImage(poster)) {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            Gradient(g,0,253,p[0],p[1]);
            if (palette == 1) {
                var stars = new Random(101);
                for (int i=0;i<145;i++) Dot(g,Paper,stars.Next(774),stars.Next(153),stars.Next(5,14)*.08f,stars.Next(90,230));
            }
            Dot(g,p[2],sx,sy,75);
            for (int i=0;i<22;i++) {
                int x=r.Next(780), y=r.Next(130,247);
                Line(g,p[2],r.Next(1,4),x,y,x+r.Next(60,210),y,r.Next(18,70));
            }
            for (int i=0;i<4;i++) {
                int x = (sx<400 ? 529 : 213)+i*32, y = 100+r.Next(-25,14);
                float s = 1-i*.12f;
                using (var pen = new Pen(C(p[7]),2*s)) {
                    g.DrawBezier(pen,x-11*s,y-6*s,x-6*s,y-6*s,x-3*s,y-4*s,x,y);
                    g.DrawBezier(pen,x,y,x+2*s,y-5*s,x+6*s,y-9*s,x+12*s,y-9*s);
                }
            }
            if (variation%2==1) { g.TranslateTransform(774,0); g.ScaleTransform(-1,1); }
            int d = variation*15;
            Ridge(g,p[3],seed,7,128,159,151,172+d,196,213,207,231,241,240,252,258,256);
            Ridge(g,p[5],seed+1,5,171,186,207,223,221+d,235,239+d,256,259,268,287,283,294);
            Gradient(g,252,470,p[4],p[6]);
            for (int i=0;i<460;i++) {
                int x=r.Next(774), y=r.Next(254,413);
                Line(g,i%2==0 ? p[1] : p[6],r.Next(1,3),x,y,x+r.Next(5,85),y,r.Next(30,91));
            }
            int sun = variation%2==0 ? sx : 774-sx;
            for (int i=0;i<180;i++) {
                int y=r.Next(254,384), x=sun+r.Next(-72,72)*(y-170)/162;
                Line(g,p[2],r.Next(1,4),x-13,y,x+r.Next(2,23),y,r.Next(110,220));
            }
            var mid = Ridge(g,p[6],seed+2,6,178,203,217,243,249,271,281,336,405,417,432,451,464);
            for (int i=0;i<87;i++) {
                int x=r.Next(325);
                Fir(g,r,p[6],x,mid[x].Y+6,r.Next(22,82)*(1-x/382f));
            }
            // A sea stack on the far side of the inlet.
            using (var b = new SolidBrush(C(p[6]))) {
                int x = 637-d;
                g.FillPolygon(b,new[] {new Point(x-71,306),new Point(x-44,294),new Point(x-30,263),
                    new Point(x-22,259),new Point(x-10,240),new Point(x+6,235),new Point(x+15,242),
                    new Point(x+22,265),new Point(x+37,274),new Point(x+49,298),new Point(x+81,306)});
                g.FillPolygon(b,new[] {new Point(x+40,305),new Point(x+68,277),new Point(x+77,279),new Point(x+90,305)});
            }
            var near = Ridge(g,p[7],seed+4,6,249,262,305,328,345,362,373,397,382,369,364,325,305);
            for (int i=0;i<138;i++) {
                int x=r.Next(774);
                float y = near[x].Y+7;
                float h = r.Next(29,110)*(.24f+(float)Math.Pow(Math.Abs(x-390)/390.0,3)*1.1f);
                Fir(g,r,p[7],x,y,h);
            }
            Fir(g,r,p[7],81,307,203); Fir(g,r,p[7],130,322,161);
            Fir(g,r,p[7],710,357,195); Fir(g,r,p[7],680,364,135);
            g.ResetTransform();
            if (!finish) return;
            if (letters) {
                Label(g,"Pacifica",51,413,73,Paper,"Georgia");
                Label(g,"C A P E   K I W A N D A     /     O R E G O N",57,468,13,Paper,Bold);
                int x=692, y=435;
                using (var pen = new Pen(C(Paper,205),1)) g.DrawEllipse(pen,x-26,y-26,52,52);
                for (int k=0;k<16;k++) {
                    double a = k*Math.PI/8;
                    int u=k%4==0 ? 35 : k%2==0 ? 20 : 11;
                    Line(g,Paper,k%4==0 ? 1.6f : 1,x,y,x+u*(float)Math.Cos(a),y+u*(float)Math.Sin(a));
                }
            }
            if (border) {
                Box(g,Paper,0,0,774,13); Box(g,Paper,0,503,774,13);
                Box(g,Paper,0,0,13,516); Box(g,Paper,761,0,13,516);
            }
        }
        // Grain is baked once, never re-rendered during capture or pointer travel.
        var data = poster.LockBits(new Rectangle(0,0,774,516),ImageLockMode.ReadWrite,PixelFormat.Format32bppArgb);
        try {
            byte[] pixels = new byte[data.Stride*516];
            Marshal.Copy(data.Scan0,pixels,0,pixels.Length);
            var noise = new Random(401);
            for (int i=0;i<pixels.Length;i+=4) {
                int n = noise.Next(-7,8);
                for (int c=0;c<3;c++) pixels[i+c]=(byte)Math.Max(0,Math.Min(255,pixels[i+c]+n));
            }
            Marshal.Copy(pixels,0,data.Scan0,pixels.Length);
        } finally { poster.UnlockBits(data); }
    }

    void Compose() {
        using (var g = Graphics.FromImage(screen)) {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            g.Clear(C(Panel));
            // File bar and canvas preview.
            Round(g,Accent,24,17,36,36,10);
            for (int i=0;i<3;i++) using (var pen = new Pen(C(Panel),1.9f))
                g.DrawBezier(pen,30,36+i*5,41,36+i*5,41,25+i*5,54,25+i*5);
            Label(g,"Contour",72,35,23,Ink,Bold);
            Line(g,Edge,1,182,23,182,49);
            Label(g,"Coastal series",209,36,16,Muted);
            Line(g,Muted,1.5f,328,31,333,36);
            Line(g,Muted,1.5f,333,36,328,41);
            Label(g,"Pacifica",353,36,16,Ink,Bold);
            Round(g,hover==7 ? 0x505158 : 0x35363C,1126,16,128,40,10,0x4B4C54);
            for (int i=-1;i<=1;i+=2) for (int j=-1;j<=1;j+=2) {
                int x=1153+i*7, y=36+j*7;
                Line(g,Ink,1.5f,x,y,x-i*5,y); Line(g,Ink,1.5f,x,y,x,y-j*5);
            }
            Label(g,preview ? "Edit" : "Preview",1174,35,16,Ink,Bold);
            int cw = preview ? W : 914;
            Box(g,0x151619,0,72,cw,H-72);
            if(!preview) {
                Box(g,0x202125,0,72,914,19);
                Box(g,0x202125,0,72,19,604);
                for (int i=0;i<90;i++) {
                    int length=i%10==0 ? 11 : i%5==0 ? 7 : 4;
                    Line(g,0x606168,1,19+i*10,90,19+i*10,90-length);
                    if(i<59) Line(g,0x606168,1,18,91+i*10,18-length,91+i*10);
                }
            }
            int pw=preview ? 912 : 774, ph=pw*2/3, px=(cw-pw)/2+(preview ? 0:9), py=preview ? 92 : 126;
            for(int n=20;n>=1;n--) Box(g,0x000000,px-n,py+7-n,pw+2*n,ph+2*n,4);
            if (preview) g.DrawImage(poster,px,py,pw,ph);
            else g.DrawImageUnscaled(poster,px,py);
            Box(g,Edge,0,71,W,1);
            if (preview) return;
            Box(g,0x202125,0,676,914,44);
            Label(g,"Artboard",25,698,14,Muted);
            Label(g,"1 / 1",101,698,14,Ink,Bold);
            Label(g,"774 \u00d7 516 px",394,698,14,Muted);
            Label(g,"100%",848,698,14,Ink,Bold);
            Box(g,Edge,914,72,1,H-72);
            Label(g,"Composition",946,106,18,Ink,Bold);
            int reset = hover==6 ? Accent : Muted;
            using(var pen=new Pen(C(reset),1.65f)) g.DrawArc(pen,1182,100,13,13,220,295);
            Line(g,reset,1.55f,1182,99,1182,104);
            Line(g,reset,1.55f,1182,104,1187,104);
            Label(g,"Reset",1207,106,15,reset,Bold);
            for(int i=0;i<4;i++) {
                int x = 946+78*i;
                int borderColor = variation==i ? Accent : hover==8+i ? Ink : Edge;
                Round(g,0x17181B,x-4,131,74,52,5,borderColor,variation==i ? 2f:1f);
                g.DrawImageUnscaled(thumbnails[i],x,135);
            }
            Label(g,"Color theme",946,209,17,Ink,Bold);
            for(int i=0;i<3;i++) {
                int y=249+i*59;
                bool selected=i==palette;
                int surface=selected ? 0x393347 : hover==i ? 0x35363D : 0x2C2D32;
                Round(g,surface,942,y-23,309,46,9,selected ? Accent : Edge,selected ? 1.6f:1);
                for(int k=0;k<5;k++) {
                    int color=inks[i][new[]{7,6,0,1,2}[k]];
                    Box(g,color,958+15*k,y-10,15,20);
                }
                Label(g,names[i],1049,y,16,selected ? 0xD9CEFF : Ink,Bold);
                if(selected) {
                    Line(g,Accent,2,1217,y,1222,y+5);
                    Line(g,Accent,2,1222,y+5,1232,y-6);
                }
            }
            Box(g,Edge,942,410,309,1);
            Label(g,"Layers",946,440,17,Ink,Bold);
            for(int i=0;i<2;i++) {
                int y=482+54*i;
                bool on=i==0 ? letters : border;
                if(i==0) Label(g,"T",948,y,22,Muted,"Georgia");
                else {
                    using(var pen=new Pen(C(Muted),1.6f)) {
                        g.DrawRectangle(pen,948,y-8,17,16);
                        g.DrawRectangle(pen,952,y-4,9,8);
                    }
                }
                Label(g,i==0 ? "Typography" : "Paper border",983,y,16,Ink);
                Round(g,on ? (hover==i+3 ? 0xE2DCFF : Accent) : 0x575565,1209,y-11,40,22,11);
                Dot(g,on ? Panel : Ink,on ? 1238 : 1220,y,8.3f);
            }
            Round(g,pressed==5 ? 0xA591EA : hover==5 ? 0xE6DEFF : Accent,942,612,309,48,11);
            for(int i=0;i<2;i++) {
                int y=630+i*12, t=642-i*12;
                using(var pen=new Pen(C(Panel),1.8f)) g.DrawBezier(pen,1008,y,1016,y,1019,t,1027,t);
                Line(g,Panel,1.8f,1024,t-3,1027,t);
                Line(g,Panel,1.8f,1024,t+3,1027,t);
            }
            Label(g,"New landscape",1043,635,17,Panel,Bold);
        }
    }
}
'@
[PosterStudio]::Run($Title,$TimeoutSeconds)
