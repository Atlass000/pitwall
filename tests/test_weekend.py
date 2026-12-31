"""The weekend collector and the news rules. Every headline, result and forecast here is INVENTED. Nothing was said by a real source or happened."""

# ---------------------------------------------------------------- invented headlines
# The setting: the British Grand Prix of 2027 at Silverstone, a sprint weekend, read on its Friday evening.
# A label holds what a careful reader may take from the headline alone: (kind, driver or team, places). Empty: nothing may be used.
# CHECK was written and committed before pitwall/news.py existed. The rules were not changed after they were scored on it.
CHECK = [
    ("Hadjar handed five-place grid penalty for British Grand Prix", [("grid_penalty", "isack-hadjar", 5)]),
    ("Gasly gets 10-place grid drop at Silverstone after gearbox change", [("grid_penalty", "pierre-gasly", 10)]),
    ("Stroll to start British GP from the pit lane", [("pit_lane_start", "lance-stroll", None)]),
    ("Albon to start from the back of the grid at Silverstone", [("grid_penalty", "alexander-albon", 22)]),
    ("Russell given three-place grid penalty for impeding Piastri", [("grid_penalty", "george-russell", 3)]),
    ("Ocon replaces Bearman at Haas for British Grand Prix", [("substitution", "esteban-ocon", None)]),
    ("Alonso ruled out of British Grand Prix through illness", [("not_racing", "fernando-alonso", None)]),
    ("Hulkenberg will miss Silverstone race after practice crash", [("not_racing", "nico-hulkenberg", None)]),
    ("Leclerc takes new power unit for British GP", [("power_unit", "charles-leclerc", None)]),
    ("McLaren brings major upgrade package to Silverstone", [("upgrade", "mclaren", None)]),
    ("Bottas hit with grid penalty: Cadillac driver drops five places at Silverstone", [("grid_penalty", "valtteri-bottas", 5)]),
    ("FIA confirms 20-place grid penalty for Verstappen at British Grand Prix", [("grid_penalty", "max-verstappen", 20)]),
    ("Sainz demoted three places on British GP grid", [("grid_penalty", "carlos-sainz-jr", 3)]),
    ("Tsunoda to stand in for injured Lawson at British GP", [("substitution", "yuki-tsunoda", None)]),
    ("Perez set for pit lane start after Cadillac changes set-up under parc ferme", [("pit_lane_start", "sergio-perez", None)]),
    ("Could Hamilton face a grid penalty at Silverstone?", []),
    ("Norris faces possible five-place grid penalty for British GP", []),
    ("Verstappen avoids grid penalty after stewards' investigation", []),
    ("Leclerc denies he will miss British Grand Prix", []),
    ("Why Piastri's five-place grid penalty in Austria still hurts", []),
    ("Antonelli cleared after impeding inquiry, keeps front row", []),
    ("Lindblad given three-place grid penalty for sprint at Silverstone", []),
    ("F2: Tsolov handed five-place grid penalty for Silverstone feature race", []),
    ("Colapinto on his ten-place penalty last year: 'It made me stronger'", []),
    ("Hamilton and Leclerc summoned to stewards over pit lane incident", []),
    ("Russell fined for speeding in the pit lane at Silverstone", []),
    ("Bortoleto under investigation for impeding, penalty looms", []),
    ("Camara handed five-second penalty for track limits in British GP", []),
    ("Mercedes rules out new power unit for Russell at Silverstone", []),
    ("Which drivers are at risk of engine penalties in 2027?", []),
    ("Piastri: I would rather start from the pit lane than copy Norris", []),
    ("On this day: Alonso starts from the back of the grid at Silverstone", []),
    ("Carlos Sainz Sr. to miss Dakar stage after penalty", []),
    ("Hadjar and Verstappen both given five-place grid penalties at Silverstone", []),
    ("Ferrari boss: Hamilton penalty would have been unfair", []),
    ("Lawson handed five-place grid penalty for Belgian Grand Prix", []),
]
