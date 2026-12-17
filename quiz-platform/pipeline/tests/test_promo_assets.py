

def test_mask_cache_is_not_taken_for_the_photo(tmp_path):
    from PIL import Image
    from alias_pipeline.promo.assets import fetch_images
    Image.new("RGB", (8, 8)).save(tmp_path / "q1.png")
    Image.new("L", (8, 8)).save(tmp_path / "q1.mask.png")
    got, failed = fetch_images(object(), [{"question_id": "q1", "video_id": "https://x/a.png"}], tmp_path)
    assert got == {"q1": tmp_path / "q1.png"} and not failed
