from sga.optimizer import OptimizationRequest

from ..pdp.helpers import NOW, ident


def oreq(role, needs, aggregated=True, cohort=100, valid_until=None, now=NOW):
    return OptimizationRequest(ident(role, valid_until), tuple(needs), aggregated, cohort, now)


def question_request(q):
    return oreq(q.role, q.needs, q.aggregated, q.cohort)
