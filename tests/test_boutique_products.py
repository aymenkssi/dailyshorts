import io

import pytest


def test_add_media_queue(tmp_state):
    from boutique import products
    with pytest.raises(ValueError):
        products.add({"name": "", "facts": "x" * 30})
    with pytest.raises(ValueError):
        products.add({"name": "A", "facts": "court"})
    a = products.add({"name": "Lampe pliante", "facts": "Lampe LED pliable rechargeable USB-C"})
    b = products.add({"name": "Gourde", "facts": "Gourde isotherme 500 ml en inox"})
    assert products.next_ready() is None  # pas encore de média
    with pytest.raises(ValueError, match="Format"):
        products.add_media(b, "virus.exe", io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="lourd"):
        products.add_media(b, "big.jpg", io.BytesIO(b"x" * 2000), max_bytes=1000)
    name = products.add_media(b, "Démo déballage.JPG", io.BytesIO(b"fake"))
    assert name.endswith(".jpg") and "/" not in name
    assert products.next_ready()["id"] == b
    products.add_media(a, "photo.png", io.BytesIO(b"fake"))
    assert products.next_ready()["id"] == a  # a est avant b dans la file
    products.move(b, -1)
    assert [p["id"] for p in products.queue()] == [b, a]
    products.set_status(b, "utilisé", "2026-12-12")
    assert products.next_ready()["id"] == a
    products.set_status(b, "file", front=True)
    assert products.queue()[0]["id"] == b
    with pytest.raises(ValueError):
        products.media_path(b, "../product.json")
    with pytest.raises(ValueError):
        products.get("../../etc")
    products.remove(a)
    assert products.get(a) is None


def test_persona_photos_and_reference(tmp_state):
    from PIL import Image

    from boutique import persona
    buf = io.BytesIO()
    Image.new("RGB", (1200, 655), (180, 140, 120)).save(buf, "JPEG")
    buf.seek(0)
    name = persona.add_photo("perso.jpg", buf)
    assert persona.photos() == [name]
    with pytest.raises(ValueError):
        persona.add_photo("x.jpg", io.BytesIO(b"not an image"))
    with pytest.raises(ValueError):
        persona.add_photo("x.gif", io.BytesIO(b"GIF89a"))
    persona.set_reference_from_photo(name)
    assert Image.open(persona.REF).size == (496, 496)
    assert persona.get()["ref_photo"] == name and persona.get()["mode"] == "photos"
    with pytest.raises(ValueError):
        persona.photo_path("../persona.json")
