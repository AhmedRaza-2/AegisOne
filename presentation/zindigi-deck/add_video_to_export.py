"""Make the deck's HTML export play the demo video on slide 10.

Why: the deck editor's HTML export keeps only the poster picture of a video slide. This script
takes that exported file and embeds the clip in it, so slide 10 plays on click and the single
HTML file still works after you move or e-mail it.

Usage (after exporting the deck as HTML):
    python add_video_to_export.py "D:/downloads/AegisOne Zindigi Pitch.html"
Writes "<name> (with video).html" next to it; the original is left alone.
"""
import base64
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
VIDEO = HERE / "AegisOne_demo_slide.mp4"

src = Path(sys.argv[1])
out = src.with_name(src.stem + " (with video).html")
html = src.read_text(encoding="utf-8")

m = re.search(r'<img[^>]*alt="AegisOne product demo[^>]*>', html)
if not m:
    sys.exit("Could not find the demo slide's poster picture in this export (is slide 10 still there?)")

wrapper = (
    '<div class="aegis-demo" style="position:absolute;left:0;top:0;width:100%;height:100%;cursor:pointer">'
    + m.group(0)
    + '<video class="aegis-demo-video" playsinline preload="none" style="position:absolute;left:0;top:0;'
      'width:100%;height:100%;object-fit:cover;background:#06112a;display:none"></video></div>'
)
html = html[: m.start()] + wrapper + html[m.end():]

b64 = base64.b64encode(VIDEO.read_bytes()).decode()
script = """<script type="text/plain" id="aegis-demo-data">%s</script>
<script>
(function () {
  var vid = null, started = false;
  function box() { return document.querySelector('.aegis-demo'); }
  function start() {
    var b = box(); if (!b) return;
    vid = b.querySelector('video');
    if (!started) {
      var bin = atob(document.getElementById('aegis-demo-data').textContent.trim());
      var bytes = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      vid.src = URL.createObjectURL(new Blob([bytes], { type: 'video/mp4' }));
      started = true;
    }
    b.querySelector('img').style.display = 'none';
    vid.style.display = 'block';
    vid.play();
  }
  // capture phase: a click on the demo slide plays/pauses the video instead of advancing the deck
  document.addEventListener('click', function (e) {
    var b = box();
    if (!b || !b.contains(e.target)) return;
    e.stopPropagation(); e.preventDefault();
    if (!started || vid.style.display === 'none') start();
    else if (vid.paused) vid.play(); else vid.pause();
  }, true);
  // leaving the slide pauses it
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (es) {
      es.forEach(function (en) { if (!en.isIntersecting && vid && !vid.paused) vid.pause(); });
    }, { threshold: 0.2 }).observe(box());
  }
})();
</script>
""" % b64
i = html.rfind("</body>")
out.write_text(html[:i] + script + html[i:], encoding="utf-8")
print("written:", out, f"({out.stat().st_size / 1e6:.1f} MB)")
