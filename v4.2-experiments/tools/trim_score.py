"""Adapt the archived two-arm tally for a third arm, without touching distributed inputs."""
from unittest.mock import patch
from tools import desk,trim
from study.score import paired

def base_pair(direct,aided,brief):
    # desk.combine precomputes the direct/aided comparison using *all* arms.
    # The third map is not a PRNG seed. trim.combine adds both brief pairs later.
    if not direct.keys()==aided.keys()==brief.keys():
        raise ValueError("incomplete arm")
    return paired(direct,aided)

def combine():
    validate_original=desk.validate
    validate_reader=trim.validate
    def run_reader(who):
        # Use the original coordinate validator while the three-arm adapter is active.
        with patch.object(desk,"validate",validate_original):
            return validate_reader(who)
    with patch.object(desk,"paired",base_pair),patch.object(trim,"validate",run_reader):
        trim.execute("combine")

if __name__=="__main__":
    combine()
