import pytest

from boutique import script

PRODUCT = {"name": "Lampe pliante", "price": "", "facts": "Lampe LED pliable, 3 intensités, batterie rechargeable USB-C, "
           "autonomie annoncée de 8 heures.", "media": ["01-demo.mp4", "02-photo.jpg"]}


def make(narrations, caption="Une lampe qui se plie."):
    scenes = []
    for i, n in enumerate(narrations):
        if i % 2 == 0:
            scenes.append({"type": "persona", "narration": n, "shot": "medium shot, smiling"})
        else:
            scenes.append({"type": "product", "narration": n, "media": i % 2})
    return {"title": "t", "caption": caption, "hashtags": ["#lampe", "deco"], "scenes": scenes}


@pytest.mark.parametrize("phrase", [
    "Je l'utilise tous les soirs",
    "J'ai testé cette lampe pendant une semaine",
    "Depuis que j'ai cette lampe tout a changé",
    "Ma peau est plus belle",
    "Chez moi elle est sur la table",
    "Moi, j'adore ce truc",
    "Je ne peux plus m'en passer",
    "J’en suis fan",
])
def test_first_person_experience_is_refused(phrase):
    issues = script.compliance_issues(make([phrase, "Elle se plie en deux."]), PRODUCT)
    assert any("faux témoignage" in i for i in issues), issues


def test_clean_presentation_passes():
    sc = make(["Tu perds toujours ta lampe de bureau ?", "Celle-ci se plie et tient dans un sac.",
               "Trois intensités, recharge en USB-C.", "Le lien est dans la vidéo."])
    assert script.compliance_issues(sc, PRODUCT) == []


def test_claims_and_urgency_need_the_product_sheet():
    sc = make(["Résultat garanti !", "Stock limité, dépêche-toi."])
    issues = script.compliance_issues(sc, PRODUCT)
    assert len([i for i in issues if "promesse" in i]) >= 2
    allowed = dict(PRODUCT, facts=PRODUCT["facts"] + " Garantie 2 ans.")
    assert not any("garanti" in i for i in script.compliance_issues(make(["Elle est garantie deux ans."]), allowed))


def test_price_only_if_given():
    sc = make(["Elle coûte 19,99 € seulement", "Elle se plie."])
    assert any("prix" in i for i in script.compliance_issues(sc, PRODUCT))
    assert not any("prix" in i for i in script.compliance_issues(sc, dict(PRODUCT, price="19,99 €")))


def test_validate_structure_and_length():
    check = script.validate(PRODUCT, seconds=10)  # ~24 mots
    good = make(["Tu perds toujours ta lampe de bureau le soir ?", "Celle-ci se plie et tient dans un sac.",
                 "Trois intensités et une recharge en USB-C.", "Le lien est juste dans la vidéo."])
    out = check(good)
    assert out["hashtags"] == ["lampe", "deco"]
    with pytest.raises(ValueError, match="mots"):
        check(make(["Trop court.", "Oui.", "Non."]))
    bad_media = make(["Tu perds toujours ta lampe de bureau le soir ?", "Celle-ci se plie et tient dans un sac.",
                      "Trois intensités et une recharge en USB-C.", "Le lien est juste dans la vidéo."])
    bad_media["scenes"][1]["media"] = 7
    with pytest.raises(ValueError, match="média"):
        check(bad_media)
    only_persona = {**good, "scenes": [dict(s, type="persona", shot="x") for s in good["scenes"]]}
    with pytest.raises(ValueError, match="produit"):
        check(only_persona)


def test_full_caption_contains_disclosure():
    cap = script.full_caption({"caption": "Une lampe.", "hashtags": ["lampe"]}, "Image virtuelle · Collaboration commerciale")
    assert "Image virtuelle" in cap and "#lampe" in cap


def test_write_retries_until_compliant(monkeypatch):
    """Le premier script contient un faux témoignage : il est refusé et redemandé."""
    from shorts import script_writer as llm
    good = make(["Tu perds toujours ta lampe de bureau le soir ?", "Celle-ci se plie et tient dans un sac.",
                 "Trois intensités et une recharge en USB-C.", "Le lien est juste dans la vidéo."])
    bad = make(["Je l'utilise tous les soirs depuis un mois, franchement.", "Celle-ci se plie et tient dans un sac.",
                "Trois intensités et une recharge en USB-C.", "Le lien est juste dans la vidéo."])
    import json
    answers = iter([json.dumps(bad), json.dumps(good), json.dumps(good)])
    monkeypatch.setattr(llm, "_endpoints", lambda purpose: [("fake", None, None, "m")])
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: next(answers))
    out = script.write(PRODUCT, {"name": "Lina", "tone": "amical"}, seconds=10)
    assert script.compliance_issues(out, PRODUCT) == []
