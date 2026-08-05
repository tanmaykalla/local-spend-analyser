from .axis_atlas import AxisAtlasParser
from .generic import GenericStatementParser
from .hdfc_swiggy import HdfcSwiggyParser
from .icici import IciciAmazonPayParser, IciciCoralParser
from .sbi_prime import SbiPrimeParser


def select_parser(text: str):
    for parser_type in (
        AxisAtlasParser,
        SbiPrimeParser,
        HdfcSwiggyParser,
        IciciAmazonPayParser,
        IciciCoralParser,
        GenericStatementParser,
    ):
        if parser_type.can_parse(text):
            return parser_type()
    raise ValueError("No parser supports this statement")


__all__ = [
    "AxisAtlasParser",
    "SbiPrimeParser",
    "HdfcSwiggyParser",
    "IciciAmazonPayParser",
    "IciciCoralParser",
    "GenericStatementParser",
    "select_parser",
]
