from collections import namedtuple

Domain = namedtuple("Domain", "name needs")
ORDER = ("lookups", "stock", "claims")


def find():
    return Domain("lookups", ()), Domain("stock", ("lookups",)), Domain("claims", ("stock",))
