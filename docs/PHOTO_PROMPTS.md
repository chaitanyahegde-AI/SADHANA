# Photos for the shop: what to make, where to put it

Make the images, put them in a zip with **the same folder structure as below**, and send it.
Or copy them yourself into `static/images/` and restart. No code change is needed: the shop finds them by file name.

```
images/
  hero.jpg  hero-2.jpg  band.jpg  about-hero.jpg  portrait.jpg  account.jpg  login.jpg
  category-wild-honey.jpg  category-hill-honey.jpg  category-kokum-syrups.jpg  category-combo-packs.jpg
  products/<slug>.jpg        one photo per product (list below)
  cutouts/<slug>.png         bottle on a TRANSPARENT background, for the flavour spin
  labels/<slug>.png          flat label artwork, wrapped around the 3D bottle
  spin/<slug>/01.png ... 24.png   OPTIONAL real-photo 360 (replaces the 3D bottle for that product)
```

Rules for all photos
* JPG, quality about 80, under 400 KB each. Cutouts and labels: PNG.
* No text, logos or watermarks inside photos (the site adds its own text). Labels are the exception.
* Same light everywhere: warm, soft, late-afternoon sun, earthy browns and honey gold, natural props
  (wood, jute, banana leaf, laterite stone, brass). Calm and premium, not busy.

Add this to the end of **every** prompt:
> photorealistic, natural soft window light, shallow depth of field, warm honey-gold and earthy brown palette, premium minimal food photography, no text, no logo, no watermark

---

## 1. Page photos

| File | Size | Prompt |
|---|---|---|
| `hero.jpg` | 2400×1350 | A glass bottle of dark amber wild honey on a rough laterite stone ledge in a misty Western Ghats forest at golden hour, a honey dipper resting beside it with a slow drip catching the sun, wild flowers and moss in the soft background, empty space on the left for text |
| `hero-2.jpg` | 2400×1350 | Close-up of golden honey pouring in a thick ribbon from a wooden dipper into a small brass bowl, backlit so the honey glows, dark warm background |
| `band.jpg` | 2400×900 | Wide shot of wild rock-bee honeycombs hanging under a cliff overhang in the Karnataka hills, seen from a distance, morning haze, no people, wide panoramic crop |
| `about-hero.jpg` | 2000×1200 | Hands of a local honey gatherer holding a piece of fresh dripping honeycomb over a woven bamboo basket, forest village setting, face not shown |
| `portrait.jpg` | 1200×1500 | Rustic wooden table with three honey bottles of different shades and a bottle of deep red kokum syrup, dried kokum fruit and honeycomb pieces around them, vertical composition |
| `account.jpg` | 1600×1200 | Calm flat lay of a honey jar, a cup of tea, a linen napkin and a sprig of tulsi on cream paper, lots of empty space |
| `login.jpg` | 1200×1600 | Vertical close-up of honeycomb cells filled with glowing golden honey, very soft focus at the edges |

## 2. Category photos (1600×1200)

| File | Prompt |
|---|---|
| `category-wild-honey.jpg` | A bottle of very dark amber wild forest honey beside a piece of wild rock-bee comb on dark wood, smoky forest background |
| `category-hill-honey.jpg` | A bottle of bright golden hill honey on a mossy rock with coffee and pepper plants of the Malnad hills behind |
| `category-kokum-syrups.jpg` | A glass bottle of deep crimson kokum syrup with a glass of kokum sherbet with ice, dried kokum rinds and fresh kokum fruit, on a banana leaf |
| `category-combo-packs.jpg` | An eco gift box of kraft paper and jute string, opened to show two honey bottles and one kokum syrup bottle nested in dry straw |

## 3. Product photos: `products/<slug>.jpg` (1600×1600, square)

Photograph **your real bottles** if you can (phone camera is fine: daylight near a window, plain cream background).
That is better than AI for products. If you use AI, the prompt is:
> A single [DESCRIPTION] standing on a plain warm cream background, centred, front label facing camera, soft shadow, square studio product shot

| File (`products/…jpg`) | [DESCRIPTION] |
|---|---|
| `hejjenu-wild-rock-bee-honey-1-l` | tall 1 litre glass bottle of dark amber wild rock-bee honey with a gold cap |
| `hejjenu-wild-rock-bee-honey-500-ml` | 500 ml glass bottle of dark amber wild rock-bee honey with a gold cap |
| `betta-hill-honey-1-l` | tall 1 litre glass bottle of bright golden hill honey with a gold cap |
| `betta-hill-honey-500-ml` | 500 ml glass bottle of bright golden hill honey with a gold cap |
| `malnad-kokum-syrup-750-ml` | 750 ml glass bottle of deep crimson kokum syrup |
| `kokum-syrup-with-honey-750-ml` | 750 ml glass bottle of dark ruby kokum syrup with honey |
| `sadhana-family-pack-5-bottles` | five honey and kokum bottles in a row, different shades from gold to crimson |
| `honey-duo-gift-box` | kraft gift box holding two honey bottles, one dark amber and one golden |
| `kokum-and-honey-summer-combo` | one golden honey bottle and one crimson kokum syrup bottle side by side with a glass of kokum sherbet |
| `raw-honeycomb-slab-400-g` | short wide glass jar holding a thick slab of raw honeycomb in golden honey |

Five products already have photos (onduhejje, ondubetta, ardhabetta, kokkum, mainhon). You only need new ones for the rest,
or to replace those. Products with no photo show a neat placeholder until you add one.

## 4. Flavour spin cutouts: `cutouts/<slug>.png` (1200×1800, transparent)

Same file names as section 3, but **`.png` with the background removed**. These show while the 3D bottle loads,
and on phones that cannot do 3D.

1. Take the product photo (or make one with the prompt in section 3, background "plain light grey").
2. Remove the background: remove.bg, Canva "Background remover", or Photoshop. Save as PNG.
3. Crop so the bottle fills the height with a little space on top and bottom.

## 5. 3D bottle labels: `labels/<slug>.png` (2048×900)

This is the label as a **flat strip**, as if you peeled it off the bottle and laid it flat.
The 3D bottle wraps it all the way round.

```
 0 ─────────── 512 ─────────── 1024 ────────────────── 2048 px
 |   FRONT (centred at 512)    |   BACK: ingredients, batch, FSSAI  |
```

* The **front** of the label is centred at 512 px from the left (the left half is the front).
* The right half is the back (ingredients, net quantity, FSSAI no., "Best before").
* Fill the whole strip with a background colour: no transparent edges.
* Easiest: scan or photograph your real printed label flat, and stretch it to 2048×900.
* Without one, the shop draws a clean label automatically from the product name, so this is optional.

Prompt (if designing with AI or Canva):
> Flat horizontal product label design for a premium Indian honey brand "Sadhana", 2048x900, left half is the front with the product name "[NAME]" in an elegant serif, a small bee and leaf line drawing, cream paper texture, gold foil accents; right half is the back panel with small neat text blocks; flat, front-on, no bottle, no perspective

## 6. Optional: real-photo 360 (`spin/<slug>/01.png` … `24.png`)

The most realistic option: your **real bottle** turning, made from photos. If a product has this folder,
the spin uses these photos for it instead of the 3D bottle. Products without one keep the 3D bottle.

1. Put the bottle on a lazy Susan or turntable, in front of a plain wall, with the phone on a stand (do not move it).
2. Mark 24 even steps on the turntable (every 15°). Take one photo per step, all the way round.
3. Remove the background from all 24 (remove.bg does batches), crop them all the same, 1200×1800 PNG.
4. Name them `01.png` to `24.png` in turning order and put them in `static/images/spin/<slug>/`.

No AI prompt for this: AI cannot keep the same bottle consistent across 24 angles. Real photos only.

---

### New product later?
Look at its web address, for example `/product/wild-jamun-honey-500-ml`: the slug is `wild-jamun-honey-500-ml`.
Save its photos as `products/wild-jamun-honey-500-ml.jpg`, `cutouts/wild-jamun-honey-500-ml.png`, `labels/wild-jamun-honey-500-ml.png`.
In **Admin → Products** you can change the bottle colour used in the 3D spin (the colour box next to Stock).
