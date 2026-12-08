# Photos still needed

Put these in a zip with the **same folders and file names** and send it,
or copy them into `static/images/` yourself and restart. The shop finds them by file name, no code changes.

Rules for every photo
* JPG, quality about 80, under 400 KB.
* Same style as your existing photos (bottle on a rock, forest stream behind, soft daylight).
* No text, logos or watermarks added on top.

Add this to the end of **every** AI prompt:
> photorealistic, natural soft daylight, shallow depth of field, warm honey-gold and earthy brown tones, premium minimal food photography, no added text, no logo, no watermark

---

## 1. Product photos for the book (most important)

Each product gets a full page in the book, so the photo is **portrait: 1200 × 1500 px (4:5)**,
bottle in the middle with some space around it (the edges can be cropped).

**Photographing your real bottles is best** (phone is fine: daylight, the same rock-and-stream spot
as your existing photos, phone held upright). AI cannot copy your real label exactly.

| File | What it shows | AI prompt (if you have no real photo) |
|---|---|---|
| `products/hejjenu-wild-rock-bee-honey-500-ml.jpg` | the 500 ml wild honey bottle | A 500 ml clear plastic bottle of very dark amber wild honey with a white cap and a peach paper label, standing on a mossy rock beside a forest stream, vertical portrait |
| `products/kokum-syrup-with-honey-750-ml.jpg` | kokum syrup with honey | A 750 ml bottle of deep ruby-red kokum syrup with a white cap, a glass of kokum sherbet with ice beside it and a few dried kokum rinds, on a laterite stone, forest behind, vertical portrait |
| `products/honey-duo-gift-box.jpg` | gift box with two honey bottles | An open kraft-paper gift box tied with jute string holding two honey bottles, one dark amber and one golden, nested in dry straw, on a wooden table, vertical portrait |
| `products/kokum-and-honey-summer-combo.jpg` | one honey + one kokum bottle | A golden honey bottle and a deep crimson kokum syrup bottle side by side on a sunlit rock, a glass of chilled kokum drink in front, summer light, vertical portrait |
| `products/raw-honeycomb-slab-400-g.jpg` | honeycomb | A thick slab of raw golden honeycomb in a short wide glass jar, honey dripping from a piece lifted on a wooden knife, on dark wood, vertical portrait |

Already have photos (keep, or send better portrait ones with the same name to replace them):
`onduhejje.jpg` (Hejjenu 1 L), `ondubetta.jpg` (Betta 1 L), `ardhabetta.jpg` (Betta 500 ml),
`kokkum.jpg` (Malnad kokum), `mainhon.jpg` (Family pack).
To replace one, send it as `products/<product web name>.jpg`, for example `products/betta-hill-honey-1-l.jpg`,
and set it in **Admin → Products** or tell me and I will switch it.

## 2. Two page photos still missing

| File | Size | AI prompt |
|---|---|---|
| `about-hero.jpg` (Our story page) | 2000 × 1200 | Hands of a local honey gatherer holding a piece of fresh dripping honeycomb over a woven bamboo basket, forest village in the background, face not shown |
| `portrait.jpg` (Our story page) | 1200 × 1500 | Rustic wooden table with three honey bottles of different shades and one bottle of deep red kokum syrup, dried kokum fruit and honeycomb pieces around them, vertical |

## 3. Optional: book cover

The first page of the book is a designed cover with your logo, so no photo is needed.

---

### Adding a product later
Its web address shows its name, for example `/product/wild-jamun-honey-500-ml`.
Save its photo as `products/wild-jamun-honey-500-ml.jpg` (1200 × 1500) and it appears in the book automatically.
The colour box in **Admin → Products** sets that product's colour in the book (dot, button and background glow).
