using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Xml;
using System.Xml.Serialization;

public static class LegacyRender
{
    public static void Watermark(Graphics graphics, Rectangle bounds, string path, float opacity, Color? key)
    {
        using (var source = new Bitmap(path))
        using (var layer = new Bitmap(source.Width, source.Height, PixelFormat.Format32bppArgb)) {
            for (int y = 0; y < source.Height; y++) {
                for (int x = 0; x < source.Width; x++) {
                    Color pixel = source.GetPixel(x, y);
                    if (key.HasValue && pixel.R <= key.Value.R && pixel.G <= key.Value.G && pixel.B <= key.Value.B)
                        continue;
                    int alpha = (int)Math.Round(pixel.A * opacity);
                    if (alpha > 0) layer.SetPixel(x, y, Color.FromArgb(alpha, pixel.R, pixel.G, pixel.B));
                }
            }
            graphics.DrawImage(layer, bounds, 0, 0, layer.Width, layer.Height, GraphicsUnit.Pixel);
        }
    }

    public static int Main(string[] args)
    {
        if (args.Length != 4) return 2;
        string work = args[1], ffmpeg = args[2];
        switch (args[0]) {
            case "matchday":
                DerbyMatch match;
                using (var input = XmlReader.Create(Path.Combine(work, "match.xml"))) {
                    match = (DerbyMatch)new XmlSerializer(typeof(DerbyMatch)).Deserialize(input);
                }
                var simulation = DerbyPhysics.Simulate(int.Parse(args[3], CultureInfo.InvariantCulture), true);
                DerbyPhysics.Save(simulation, work);
                DerbyPicture.Run(simulation, match, work, ffmpeg);
                return 0;
            case "returnreplay":
                ComparisonVideo.Run(work, ffmpeg, args[3]);
                return 0;
            default:
                return 2;
        }
    }
}
