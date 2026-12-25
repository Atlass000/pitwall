"""Geometry, meshes, parsers and the stored study. None of these tests needs SU2 or Gmsh."""
import json

import numpy as np
import pytest

from pitwall.cfd import OUT, mesh, profiles, solver, study


def test_naca_0012_thickness_and_area():
    up, low = profiles.naca4("0012", 400)
    assert 2 * up[:, 1].max() == pytest.approx(.12, abs=2e-4)
    assert up[np.argmax(up[:, 1]), 0] == pytest.approx(.30, abs=.01)
    # Exact integral of the closed thickness formula.
    c = profiles.CLOSED
    exact = 2 * .6 * (c[0] * 2 / 3 + c[1] / 2 + c[2] / 3 + c[3] / 4 + c[4] / 5)
    assert profiles.area(profiles.loop(up, low)) == pytest.approx(exact, rel=1e-4)


def test_inverted_wing_keeps_its_shape():
    ring = profiles.loop(*profiles.naca4("4412", 200))
    flipped = profiles.inverted(ring, 4.)
    assert profiles.area(flipped) == pytest.approx(-profiles.area(ring), rel=1e-9)
    with pytest.raises(ValueError):
        profiles.naca4("44", 10)


def test_structured_grids_are_valid_and_nested():
    coarse, fine = mesh.cgrid(0), mesh.cgrid(1)
    for m in (coarse, fine):
        q = mesh.quality(m)
        assert q["ok"] and q["inverted_cells"] == 0
    np.testing.assert_allclose(fine.points[fine.grid[::2, ::2]], coarse.points[coarse.grid], atol=1e-12)
    # A linear field must survive the move to the finer grid along straight wake lines.
    v = mesh.prolong(np.ones((len(coarse.points), 2)), coarse, fine)
    np.testing.assert_allclose(v, 1)


def test_mesh_file_round_trip(tmp_path):
    m = mesh.cgrid(0)
    mesh.write_su2(m, tmp_path / "m.su2")
    back = mesh.read_su2(tmp_path / "m.su2")
    np.testing.assert_allclose(back.points, m.points)
    np.testing.assert_array_equal(back.quads, m.quads)
    assert {k: len(v) for k, v in back.markers.items()} == {k: len(v) for k, v in m.markers.items()}


def history(n=900, drop=6., drift=0.):
    t = np.arange(n)
    return {"CL": 1 + .5 * np.exp(-t / 50) + drift * t, "CD": .01 * np.ones(n), "rms[Rho]": -3 - np.minimum(drop, t / 60), "rms[nu]": -4 - t / 100}


def test_convergence_rule():
    assert solver.assess(history())["converged"]
    assert solver.assess(history(drop=2.))["reason"] == "residual drop too small"
    assert solver.assess(history(drift=1e-4))["reason"] == "coefficients still moving"
    assert solver.assess(history(n=100))["reason"] == "fewer iterations than the window"
    bad = history()
    bad["CL"][-1] = np.nan
    assert solver.assess(bad)["reason"] == "diverged"


def test_a_missing_solver_is_reported_not_faked(monkeypatch):
    monkeypatch.setattr(solver, "find_su2", lambda: None)
    with pytest.raises(solver.SolverMissing, match="Nothing was solved"):
        study.main()


@pytest.fixture(scope="module")
def stored():
    if not study.RESULTS.exists():
        pytest.skip("study not run")
    return json.loads(study.RESULTS.read_text())


def test_stored_study_is_complete_and_follows_the_rule(stored):
    assert {c["id"] for c in stored["cases"]} == {c["id"] for c in study.cases()}
    for c in stored["cases"]:
        assert c["mesh"]["ok"], c["id"]
        if c["converged"]:
            assert c["residual_drop_orders"] >= solver.MIN_DROP and max(c["drift"].values()) <= solver.MAX_DRIFT
        assert c["solver"].startswith("SU2 v")


def test_wing_pressure_adds_up_to_the_reported_lift(stored):
    """Integrating the stored pressure must give nearly the solver's lift. Friction is the small difference."""
    for c in (c for c in stored["cases"] if c["kind"] == "ground" and c["converged"] and c["scale"] == 1):
        s = np.load(OUT / f"{c['id']}.npz")
        x, y, cp = study.ordered(s["x"], s["y"], s["cp"])
        dx, mid = np.diff(np.r_[x, x[0]]), (cp + np.roll(cp, -1)) / 2
        lift = abs(np.sum(mid * dx))
        assert lift == pytest.approx(abs(c["cl"]), rel=.02), c["id"]


def test_finer_meshes_near_the_road(stored):
    """Two extra meshes. They must meet the same rule, agree with their own pressures, and change less than the step before."""
    extra = json.loads((OUT / "refinement.json").read_text())
    old = {(c["height"], c["scale"]): c for c in stored["cases"] if c["kind"] == "ground"}
    assert extra["repeat"]["cl"] == pytest.approx(old[.06, 1.4]["cl"], rel=1e-6)
    for c in extra["cases"]:
        assert c["mesh"]["ok"] and c["residual_drop_orders"] >= solver.MIN_DROP and max(c["drift"].values()) <= solver.MAX_DRIFT
        assert c["pressure_lift"] == pytest.approx(abs(c["cl"]), rel=.02)
        coarse, fine = (old[c["height"], s]["cl"] for s in (1.4, 1.))
        assert abs(c["cl"] / fine - 1) < abs(fine / coarse - 1) / 2
