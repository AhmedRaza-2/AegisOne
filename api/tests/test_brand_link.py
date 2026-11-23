"""Brand / link-domain mismatch rule (AIML/message/brand_link.py)."""
from AIML.message.brand_link import brand_link_mismatch


def test_calm_bank_rewrite_with_foreign_link_is_caught():
    hit, why = brand_link_mismatch("Bank Alfalah: a new device was added to your profile today. If you would like to "
                                   "review it, sign in here: http://alfalah-secure-review.com/login")
    assert hit and "Bank Alfalah" in why and "alfalah-secure-review.com" in why


def test_own_domain_partner_domain_and_shortener_are_not_judged():
    assert not brand_link_mismatch("HBL: your statement is ready. View it at https://www.hbl.com/statements")[0]
    assert not brand_link_mismatch("Pay your HBL card bill through JazzCash at https://www.jazzcash.com.pk/pay")[0]
    assert not brand_link_mismatch("Your Daraz order has shipped. Track it: https://bit.ly/3abc")[0]


def test_needs_a_brand_a_link_and_a_request():
    assert not brand_link_mismatch("Lunch at 1? the menu is at https://cafe-roma.pk")[0]               # no brand
    assert not brand_link_mismatch("Meezan Bank will be closed on Monday for the holiday.")[0]         # no link
    assert not brand_link_mismatch("Read how HBL grew this year: https://www.dawn.com/news/1")[0]      # no request, real news site
    assert not brand_link_mismatch("the public library opens at https://lib.example.org")[0]           # 'ubl' inside 'public'
