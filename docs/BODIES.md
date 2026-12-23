# Bodies: MakeHuman (CC0) on HAnim 2.0

The stages use human bodies built from MakeHuman's hm08 base mesh, macro targets, default rig weights and system assets.

**Licence:** MakeHuman's licence was clarified in September 2020. The base mesh, targets and proxies are CC0, and every system asset file carries a CC0 header. The procedural bodies remain available: `--body skin` (implicit volumes) and `--body mannequin`.

**Since V2** both dancers go through `hanim/refine.py`: MakeHuman sculpt targets reshape face and body, then loops of quads are laid around the pecs, breasts and glutes. There are four outfits: `ada` (crop top), `ada_bra` (sports bra), `rex` (tee) and `rex_bare` (shirtless). The stages use `ada` and `rex`. Soft tissue is in `SOFT-TISSUE.md`.

## Pipeline (`hanim/mh.py`, about 1 s per dancer)
1. **Body:** hm08 plus macro targets (gender, young adult, muscle/weight, ethnic mix).
   - **Ada:** female; muscle 0.45, weight 0.35; mix African 0.5 / Caucasian 0.3 / Asian 0.2.
   - **Rex:** male; muscle 0.65, weight 0.2; mix Caucasian 0.4 / Asian 0.35 / African 0.25.
2. **HAnim joint centres fitted to the body:**
   - the MakeHuman default rig's bone heads give 73 HAnim joints directly;
   - the other 73 are placed by a similarity transform between the nearest mapped ancestor and descendant.
3. **Proxies** fitted by `.mhclo` rules (barycentric reference plus scaled offsets). Body faces under clothes are removed (`delete_verts`).

   | Dancer | Hair | Outfit | Shoes | Also |
   |---|---|---|---|---|
   | Ada | ponytail01 | female_sportsuit01 | shoes01 | eyebrow001, eyelashes01, eyes |
   | Rex | short02 | male_casualsuit06 | shoes05 | eyebrow001, eyelashes01, eyes |

4. **Weights:** MakeHuman's artist-made rig weights (`default_weights.mhw`, CC0), mapped from bone to HAnim joint (up to 4 per vertex). Proxies interpolate weights from their reference vertices.
5. **Pose:** from MakeHuman's A-pose to the HAnim rest pose by LBS, with the arms down and the hands clear of the thighs. Then scaled to height (1.68 / 1.80 m) with the feet on y = 0.
6. **X3D output:**
   - one `skinCoord` + `skinNormal`;
   - one textured Shape per part: IndexedFaceSet + TextureCoordinate + PhysicalMaterial (with sRGB to linear skin tone) + ImageTexture;
   - `alphaMode='MASK'` for hair, brows and lashes;
   - per-joint `skinCoordIndex`/`skinCoordWeight`.
7. **Everything downstream uses the fitted centres:** skeleton JSON (IK, foot planting), sites, HAnimPose.

## Reproduce
```bash
bash tools/fetch_mh_assets.sh      # pinned sparse clones into third_party/ (gitignored)
python3 tools/build_web.py         # --body mh (default) | skin | mannequin
```
The resulting textures (`web/assets/mh`, ≤1024 px) and stage geometry are committed, so the lab runs without fetching.

## Measured
- **Ada:** 17,179 vertices. **Rex:** 16,407 vertices.
- Both stages lint clean, including the skin rules (indices in range, every vertex weighted, sums = 1, texCoordIndex lengths).
- **Arm IK on fitted skeletons:** the fitted arms are slightly bent at rest, so the hinge is the rest arm's bend-plane normal and the elbow angle is signed. Wrists land on target to < 0.1 mm.

## Next
- **Look development:** skin textures (CC0 skin packs), a 4.1 EnvironmentLight, outfit and hair variety per genome, idle facial motion (blinks).
- **Relaxed hand pose at rest:** the fingers splay slightly in MakeHuman's rest.
- **Hair secondary motion:** spring on the ponytail.
