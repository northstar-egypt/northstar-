"""The pathway answer key (pathway.py): who reaches the professional game."""


def test_the_pathway_answer_key_is_football_not_height():
    """About a tenth of academy footballers reach the pro game, the better players more often,
    and height has nothing to do with it."""
    import statistics as st

    from data.pipelines.synthetic.config import GeneratorConfig
    from data.pipelines.synthetic.dataset import build_dataset
    from data.pipelines.synthetic.pathway import adult_level

    ds = build_dataset(GeneratorConfig(seed=101).scaled(1000))
    key = ds.ground_truth["pathway"]["players"]
    prof = {str(p.id): p for p in ds.profiles}
    assert 0.07 < sum(v["reaches_pro"] for v in key.values()) / len(key) < 0.13
    pros = [adult_level(prof[i]) for i, v in key.items() if v["reaches_pro"]]
    rest = [adult_level(prof[i]) for i, v in key.items() if not v["reaches_pro"]]
    assert st.fmean(pros) > st.fmean(rest) * 1.3
    heights = [prof[i].adult_height_cm for i in key]
    reached = [float(v["reaches_pro"]) for v in key.values()]
    assert abs(st.correlation(heights, reached)) < 0.15
