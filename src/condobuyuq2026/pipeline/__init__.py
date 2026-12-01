"""The run pipeline: every stage declared once (pipeline.stages), run in dependency order (pipeline.run), with run-
level outputs (pipeline.outputs). Stages S0-S8 of the architecture plan:

    S0 inputs         a saved session or a shipped example (RunContext.from_session / from_example)
    S1 data           API data -- data_sources / run/manual scripts, never during a run (stale check only)
    S2-S4 builds      BUILD_STAGES: founding fits copied in, forecast checks, derived latents, rental priors,
                      manager comparison, carrying-cost priors
    S5 scenario set   scenarios.get_scenario_set (buy scenarios + shared rent cases)
    S6 case stages    CASE_STAGES: each rent case, then each buy scenario, stage by stage
    S7 run outputs    pipeline.outputs (summary, warnings, manifest)
    S8 presentation   plot data in the run database, drawn on demand (plotting.registry)

Every stage's output is saved in the run database, so any single stage can be re-run later from a saved run's inputs,
models and upstream results (pipeline.run.rerun_stage) -- no API calls, no refits of anything upstream.
"""
