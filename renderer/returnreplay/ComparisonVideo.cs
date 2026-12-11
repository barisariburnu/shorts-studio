using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;

public static class ComparisonVideo
{
    private const int Width = 1080;
    private const int Height = 1920;
    private const int Fps = 30;
    private const int Duration = 58;
    private const float Left = 175f;
    private const float Right = 951f;
    private const float Top = 442f;
    private const float Bottom = 1310f;

    private static readonly CultureInfo English = CultureInfo.GetCultureInfo("en-US");
    private static readonly CultureInfo Invariant = CultureInfo.InvariantCulture;
    private static readonly Color White = Color.FromArgb(244, 247, 255);
    private static readonly Color Muted = Color.FromArgb(169, 183, 210);
    private static readonly Color Gold = Color.FromArgb(255, 203, 121);
    private static readonly Color Violet = Color.FromArgb(174, 178, 255);
    private static readonly Color Panel = Color.FromArgb(18, 28, 49);
    private static readonly Color Border = Color.FromArgb(49, 65, 94);
    private static readonly Color Grid = Color.FromArgb(42, 57, 82);
    private static readonly Color Background = Color.FromArgb(11, 17, 33);
#if STUDIO_LINUX
    private static readonly FontFamily Sans = new FontFamily("Liberation Sans");
#else
    private static readonly FontFamily Sans = new FontFamily("Segoe UI");
#endif
    private static readonly Dictionary<string, Font> Fonts = new Dictionary<string, Font>();

    private const int SamplesPerMonth = 12;
    private static int LastMonth;
    private static int AxisTicks;
    private static double AxisStep;

    private static void SetScale(double[] first, double[] second)
    {
        double peak = Math.Max(100, Math.Max(GetPeak(first), GetPeak(second)));
        double initialStep = peak / 6;
        double order = Math.Pow(10, Math.Floor(Math.Log10(initialStep)));
        foreach (double multiplier in new double[] { 1, 2, 2.5, 5, 10 }) {
            AxisStep = multiplier * order;
            if (AxisStep >= initialStep) { break; }
        }
        AxisTicks = (int)Math.Ceiling(peak / AxisStep);
    }

    private static double GetPeak(double[] values)
    {
        double max = 0;
        foreach (double value in values) { max = Math.Max(max, value); }
        return max;
    }

    private sealed class SmoothSeries
    {
        private readonly double[] prices;
        private readonly double[] slopes;
        private readonly bool[] gaps;
        private readonly List<int> breaks = new List<int>();
        public readonly PointF[] Samples;

        public SmoothSeries(double[] prices, DateTime[] dates)
        {
            this.prices = prices;
            gaps = new bool[LastMonth];
            for (int i = 0; i < LastMonth; i++) {
                gaps[i] = 12 * (dates[i + 1].Year - dates[i].Year) + dates[i + 1].Month - dates[i].Month != 1;
                if (gaps[i]) breaks.Add(i);
            }
            slopes = new double[prices.Length];
            if (!gaps[0]) slopes[0] = prices[1] - prices[0];
            if (!gaps[LastMonth - 1]) slopes[LastMonth] = prices[LastMonth] - prices[LastMonth - 1];
            for (int i = 1; i < LastMonth; i++) {
                double before = prices[i] - prices[i - 1];
                double after = prices[i + 1] - prices[i];
                if (!gaps[i - 1] && !gaps[i] && before * after > 0) { slopes[i] = 2 * before * after / (before + after); }
            }
            Samples = new PointF[LastMonth * SamplesPerMonth + 1];
            for (int i = 0; i < Samples.Length; i++) {
                double month = i / (double)SamplesPerMonth;
                Samples[i] = new PointF(X(month), Y(ValueAt(month)));
            }
        }

        public double ValueAt(double month)
        {
            int i = Math.Min((int)month, LastMonth - 1);
            double t = month - i;
            if (gaps[i] && t < 1) return prices[i];
            double t2 = t * t;
            double t3 = t2 * t;
            return (2 * t3 - 3 * t2 + 1) * prices[i] + (t3 - 2 * t2 + t) * slopes[i]
                + (3 * t2 - 2 * t3) * prices[i + 1] + (t3 - t2) * slopes[i + 1];
        }

        public double ObservedPosition(double month)
        {
            int i = Math.Min((int)month, LastMonth - 1);
            return gaps[i] && month < i + 1 ? i : month;
        }

        public void DrawPath(GraphicsPath path, int sample)
        {
            int start = 0;
            foreach (int gap in breaks) {
                int end = gap * SamplesPerMonth;
                if (end >= sample) break;
                AddRange(path, start, end);
                start = end + SamplesPerMonth;
            }
            AddRange(path, start, sample);
        }

        private void AddRange(GraphicsPath path, int start, int end)
        {
            if (end <= start) return;
            var points = new PointF[end - start + 1];
            Array.Copy(Samples, start, points, 0, points.Length);
            path.StartFigure();
            path.AddLines(points);
        }
    }

    private static Font GetFont(int size, bool bold)
    {
        string key = size + (bold ? "b" : "r");
        Font font;
        if (!Fonts.TryGetValue(key, out font)) {
            font = new Font(Sans, size, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel);
            Fonts.Add(key, font);
        }
        return font;
    }

    private static void Text(Graphics graphics, string label, int size, bool bold, Color color,
        float x, float y, StringAlignment align = StringAlignment.Near)
    {
        using (var brush = new SolidBrush(color))
        using (var style = (StringFormat)StringFormat.GenericTypographic.Clone()) {
            style.Alignment = align;
            style.FormatFlags |= StringFormatFlags.NoClip;
            graphics.DrawString(label, GetFont(size, bold), brush, new PointF(x, y), style);
        }
    }

    private static void RoundBox(Graphics graphics, RectangleF rectangle, float radius, Color fill, Color stroke)
    {
        var d = 2 * radius;
        using (var outline = new GraphicsPath())
        using (var brush = new SolidBrush(fill))
        using (var pen = new Pen(stroke, 1.5f)) {
            outline.AddArc(rectangle.Left, rectangle.Top, d, d, 180, 90);
            outline.AddArc(rectangle.Right - d, rectangle.Top, d, d, 270, 90);
            outline.AddArc(rectangle.Right - d, rectangle.Bottom - d, d, d, 0, 90);
            outline.AddArc(rectangle.Left, rectangle.Bottom - d, d, d, 90, 90);
            outline.CloseFigure();
            graphics.FillPath(brush, outline);
            graphics.DrawPath(pen, outline);
        }
    }

    private static void SetModes(Graphics graphics)
    {
        graphics.SmoothingMode = SmoothingMode.AntiAlias;
        graphics.PixelOffsetMode = PixelOffsetMode.HighQuality;
        graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
    }


    private static float X(double month) { return Left + (Right - Left) * (float)(month / LastMonth); }
    private static float Y(double value) { return Bottom - (Bottom - Top) * (float)(value / (AxisTicks * AxisStep)); }

    private static double MonthAt(double seconds)
    {
        return Math.Max(0, Math.Min(LastMonth, seconds * Fps * LastMonth / (Duration * Fps - 1)));
    }

    private static double Ease(double value)
    {
        double t = Math.Max(0, Math.Min(1, value));
        return t * t * (3 - 2 * t);
    }

    private static Color Fade(Color color, double opacity)
    {
        return Color.FromArgb((int)Math.Round(255 * opacity), color.R, color.G, color.B);
    }

    private static void FitText(Graphics graphics, string label, int size, bool bold, Color color,
        float x, float y, float maxWidth)
    {
        using (var style = (StringFormat)StringFormat.GenericTypographic.Clone()) {
            while (size > 14 && graphics.MeasureString(label, GetFont(size, bold), new SizeF(10000, 1000), style).Width > maxWidth) {
                size--;
            }
        }
        Text(graphics, label, size, bold, color, x, y);
    }

    private static string AxisLabel(double number)
    {
        if (number >= 1e12) { return number.ToString("0.#E+0", English); }
        if (number >= 1e9) { return (number / 1e9).ToString("0.#", English) + "B"; }
        if (number >= 1e6) { return (number / 1e6).ToString("0.#", English) + "M"; }
        if (number >= 1e4) { return (number / 1e3).ToString("0.#", English) + "K"; }
        return number.ToString("0.#", English);
    }

    private static Bitmap StaticLayer(DateTime[] dates, string[] labels, string nameA, string nameB, string logoPath)
    {
        var background = new Bitmap(Width, Height, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(background)) {
            SetModes(g);
            using (var wash = new LinearGradientBrush(new Rectangle(0, 0, Width, Height),
                Color.FromArgb(13, 20, 39), Color.FromArgb(8, 13, 26), LinearGradientMode.Vertical)) {
                g.FillRectangle(wash, 0, 0, Width, Height);
            }

            using (var trim = new Pen(Gold, 3.5f)) { g.DrawLine(trim, 78, 98, 124, 98); }
            Text(g, "MONTHLY PRICE COMPARISON", 25, true, Muted, 144, 82);
            FitText(g, nameA + " or " + nameB + "?", 106, true, White, 73, 130, 925);
            Text(g, dates[0].ToString("MMM yyyy", English) + " – " + dates[LastMonth].ToString("MMM yyyy", English),
                35, false, Muted, 78, 259);

            RoundBox(g, new RectangleF(64, 330, 952, 1064), 36, Panel, Border);
            DrawWatermark(g, logoPath);
            using (var pen = new Pen(Grid, 1.5f)) {
                for (int i = 0; i <= AxisTicks; i++) {
                    double value = i * AxisStep;
                    float y = Y(value);
                    g.DrawLine(pen, Left, y, Right, y);
                    Text(g, AxisLabel(value), 24, false, Muted, 149, y - 15, StringAlignment.Far);
                }
                int divisions = Math.Min(4, LastMonth);
                for (int tick = 0; tick <= divisions; tick++) {
                    int i = (int)Math.Round((double)tick * LastMonth / divisions);
                    float x = X(i);
                    g.DrawLine(pen, x, Bottom, x, Bottom + 11);
                    Text(g, dates[i].ToString("MMM yy", English), 25, false, Muted, x, Bottom + 22, StringAlignment.Center);
                }
            }
            using (var axis = new Pen(Color.FromArgb(91, 107, 139), 1.7f)) {
                g.DrawLine(axis, Left, Top, Left, Bottom);
                g.DrawLine(axis, Left, Bottom, Right, Bottom);
            }

            RoundBox(g, new RectangleF(64, 1423, 463, 194), 29, Color.FromArgb(27, 30, 44), Border);
            RoundBox(g, new RectangleF(553, 1423, 463, 194), 29, Color.FromArgb(24, 30, 58), Border);
            SourceLabel(g, Gold, 100, 1452, labels[0]);
            SourceLabel(g, Violet, 589, 1452, labels[1]);

            using (var pen = new Pen(Border, 1.4f)) { g.DrawLine(pen, 82, 1732, 996, 1732); }
            FitText(g, "Source: " + labels[2], 25, false, Muted, 82, 1755, 915);
        }
        return background;
    }

    private static void DrawWatermark(Graphics graphics, string logoPath)
    {
        const int size = 390;
        var bounds = new Rectangle((int)((Left + Right - size) / 2), (int)((Top + Bottom - size) / 2), size, size);
#if STUDIO_LINUX
        graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
        LegacyRender.Watermark(graphics, bounds, logoPath, .14f, Color.FromArgb(74, 82, 108));
#else
        using (var logo = Image.FromFile(logoPath))
        using (var appearance = new ImageAttributes()) {
            appearance.SetColorKey(Color.FromArgb(0, 0, 0), Color.FromArgb(74, 82, 108));
            var opacity = new ColorMatrix();
            opacity.Matrix33 = .14f;
            appearance.SetColorMatrix(opacity);
            graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
            graphics.DrawImage(logo, bounds, 0, 0, logo.Width, logo.Height, GraphicsUnit.Pixel, appearance);
        }
#endif
    }

    private static void SourceLabel(Graphics graphics, Color color, float x, float y, string label)
    {
        using (var brush = new SolidBrush(color)) { graphics.FillEllipse(brush, x, y + 6, 15, 15); }
        FitText(graphics, label, 26, true, color, x + 26, y, 376);
    }


    private static void DrawSeries(Graphics graphics, SmoothSeries series, double month, Color color, float radius)
    {
        month = series.ObservedPosition(month);
        int sample = Math.Min((int)(month * SamplesPerMonth), series.Samples.Length - 1);
        PointF tip = new PointF(X(month), Y(series.ValueAt(month)));
        using (var path = new GraphicsPath())
        using (var glow = new Pen(Color.FromArgb(42, color), 12))
        using (var pen = new Pen(color, 5.5f))
        using (var brush = new SolidBrush(color))
        using (var ring = new Pen(Panel, 3.5f)) {
            series.DrawPath(path, sample);
            if (month > 0) {
                path.AddLine(series.Samples[sample], tip);
                glow.LineJoin = LineJoin.Round;
                pen.LineJoin = LineJoin.Round;
                graphics.DrawPath(glow, path);
                graphics.DrawPath(pen, path);
            }
            var dot = new RectangleF(tip.X - radius, tip.Y - radius, 2 * radius, 2 * radius);
            graphics.FillEllipse(brush, dot);
            graphics.DrawEllipse(ring, dot);
        }
    }

    private static string Value(double n) { return n.ToString(n < 1e10 ? "N2" : "0.00E+0", English); }
    private static string Return(double n)
    {
        double ret = n - 100;
        return (Math.Abs(ret) < .005 ? "" : ret > 0 ? "+" : "−") + Value(Math.Abs(ret)) + "%";
    }

    private static void DateLabel(Graphics g, DateTime[] dates, double month)
    {
        int i = Math.Min((int)month, LastMonth - 1);
        double opacity = Ease((month - i - .38) / .24);
        if (opacity < 1) {
            Text(g, dates[i].ToString("MMMM yyyy", English), 36, true, Fade(White, 1 - opacity), 980, 365, StringAlignment.Far);
        }
        if (opacity > 0) {
            Text(g, dates[i + 1].ToString("MMMM yyyy", English), 36, true, Fade(White, opacity), 980, 365, StringAlignment.Far);
        }
    }

    private static void DrawFrame(Graphics g, Bitmap backdrop, DateTime[] dates, SmoothSeries first, SmoothSeries second, string outcome, Color outcomeColor, double time)
    {
        double month = first.ObservedPosition(MonthAt(time));
        double firstValue = first.ValueAt(month);
        double secondValue = second.ValueAt(month);
        g.DrawImageUnscaled(backdrop, 0, 0);
        DateLabel(g, dates, month);
        if (month > 0) {
            using (var line = new Pen(Color.FromArgb(75, 125, 148, 185), 1.7f)) {
                line.DashStyle = DashStyle.Dash;
                g.DrawLine(line, X(month), Top, X(month), Bottom);
            }
        }

        DrawSeries(g, first, month, Gold, month < .05 ? 13 : 9);
        DrawSeries(g, second, month, Violet, month < .05 ? 6 : 9);
        FitText(g, Value(firstValue), 59, true, White, 96, 1486, 400);
        FitText(g, Value(secondValue), 59, true, White, 585, 1486, 400);
        Text(g, Return(firstValue), 27, true, Gold, 100, 1567);
        Text(g, Return(secondValue), 27, true, Violet, 589, 1567);

        double result = Ease((time - 53.75) / .85);
        if (result > 0) {
            FitText(g, outcome, 43, true, Fade(outcomeColor, result), 80, 1651, 920);
        }
    }

    public static void Run(string dir, string ffmpeg, string logoPath)
    {
        string[] lines = File.ReadAllLines(Path.Combine(dir, "monthly.txt"));
        string[] labels = File.ReadAllLines(Path.Combine(dir, "labels.txt"));
        LastMonth = lines.Length - 1;
        DateTime[] dates = new DateTime[lines.Length];
        double[] btc = new double[lines.Length], eth = new double[lines.Length];
        if (lines.Length < 2) { throw new InvalidDataException("Expected at least two monthly observations."); }
        for (int i = 0; i < lines.Length; i++) {
            string[] cells = lines[i].Split('|');
            dates[i] = DateTime.ParseExact(cells[0], "yyyy-MM-dd", Invariant);
            btc[i] = Double.Parse(cells[1], Invariant);
            eth[i] = Double.Parse(cells[2], Invariant);
        }

        SetScale(btc, eth);
        var first = new SmoothSeries(btc, dates);
        var second = new SmoothSeries(eth, dates);
        string nameA = labels[0].Split('/')[0];
        string nameB = labels[1].Split('/')[0];
        if (nameA == nameB) { nameA = labels[0]; nameB = labels[1]; }
        double gap = eth[LastMonth] - btc[LastMonth];
        bool tied = Math.Abs(gap) < .005;
        string winner = gap > 0 ? nameB : nameA;
        string outcome = tied ? "Both pairs finish level" : winner + " leads by " + Value(Math.Abs(gap)) + " percentage points";
        Color outcomeColor = tied ? White : gap > 0 ? Violet : Gold;

        using (var backdrop = StaticLayer(dates, labels, nameA, nameB, logoPath))
        using (var frame = new Bitmap(Width, Height, PixelFormat.Format24bppRgb))
        using (var g = Graphics.FromImage(frame)) {
            SetModes(g);
            var options = new ProcessStartInfo();
            options.FileName = ffmpeg;
            options.WorkingDirectory = dir;
            options.Arguments = "-hide_banner -loglevel error -y -f rawvideo -pix_fmt bgr24 -video_size 1080x1920 " +
                "-framerate 30 -i pipe:0 -an -c:v libx264 -preset veryfast -crf 17 -pix_fmt yuv420p " +
                "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -threads 5 chart.mp4";
            options.UseShellExecute = false;
            options.CreateNoWindow = true;
            options.RedirectStandardInput = true;
            using (Process encoder = Process.Start(options)) {
                try {
                    var buffer = new byte[Width * Height * 3];
                    using (Stream pipe = encoder.StandardInput.BaseStream) {
                        for (int i = 0; i < Duration * Fps; i++) {
                            DrawFrame(g, backdrop, dates, first, second, outcome, outcomeColor, i / (double)Fps);
                            var data = frame.LockBits(new Rectangle(0, 0, Width, Height),
                                ImageLockMode.ReadOnly, PixelFormat.Format24bppRgb);
                            try {
                                if (data.Stride != Width * 3) { throw new InvalidOperationException("Unexpected pixel stride"); }
                                Marshal.Copy(data.Scan0, buffer, 0, buffer.Length);
                            } finally {
                                frame.UnlockBits(data);
                            }
                            pipe.Write(buffer, 0, buffer.Length);
                            if (i > 0 && i % 300 == 0) { Console.WriteLine("Rendered " + i / Fps + " of 58 seconds."); }
                        }
                    }
                    encoder.WaitForExit();
                    if (encoder.ExitCode != 0) { throw new InvalidOperationException("FFmpeg exited with " + encoder.ExitCode); }
                } finally {
                    if (!encoder.HasExited) { encoder.Kill(); encoder.WaitForExit(); }
                }
            }
        }
    }
}
