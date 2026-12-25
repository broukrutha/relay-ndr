"""What a customer typed into an email answer, and what their mail app added. Invented mails."""

from __future__ import annotations

from email.message import EmailMessage

import pytest

from relay.notifications.inbox import automatic, own_words, sender

OURS = "relay.updates@example.com"
QUOTE = "\n> Your order could not be delivered.\n> When should we come?\n"


def mail(text, kind="plain", **headers):
    message = EmailMessage()
    message["From"] = "Asha <asha@example.org>"
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    message.set_content(text, subtype=kind)
    return message


@pytest.mark.parametrize(
    "below",
    [
        "",
        f"\n\nOn Fri, 25 Dec 2026 at 17:31, Dellivery Relay <{OURS}> wrote:\n{QUOTE}",
        f"\n\nOn Fri, 25 Dec 2026 at 17:31, Dellivery Relay <\n{OURS}> wrote:\n{QUOTE}",
        f"\n\nOn Fri, 25 Dec, 2026, 5:31 pm Dellivery Relay, <{OURS}>\nwrote:\n{QUOTE}",
        f"\n\nशुक्र, 25 दिस॰ 2026 को 5:31 pm बजे को Dellivery Relay <{OURS}> ने लिखा:\n{QUOTE}",
        f"\n\nவெள்., 25 டிச., 2026, பிற்பகல் 5:31 அன்று, Dellivery Relay <relay.updates+r0123@example.com> எழுதியது:\n{QUOTE}",
        f"\n\nSent from my iPhone\n\n> On 25 Dec 2026, at 5:31 PM, Dellivery Relay <{OURS}> wrote:\n{QUOTE}",
        f"\n\nGet Outlook for Android\n________________________________\nFrom: Dellivery Relay <{OURS}>\nSubject: x\n\nYour order",
        f"\n\n-----Original Message-----\nFrom: Dellivery Relay <{OURS}>\n\nYour order",
        "\n-- \nAsha Rao\nManager, Example Ltd\n98450 00000",
        "\n\nThanks,\nAsha",
        "\n\nThanks and regards\n\nAsha Rao\nExample Ltd",
        "\n\nநன்றி\nஆஷா",
    ],
)
@pytest.mark.parametrize("typed", ["Yes", "Monday evening please", "कल शाम को", "Flat 7, Rose Lane\nnear the bank\nBengaluru 560034"])
def test_only_what_the_customer_typed_is_left(typed, below):
    assert own_words(mail(typed + below), OURS) == typed


def test_words_that_only_look_like_an_end_are_kept():
    assert own_words(mail("Thanks"), OURS) == "Thanks"
    assert own_words(mail("Thank you, but please come on Monday"), OURS) == "Thank you, but please come on Monday"
    for wish in ("Yes\nThanks\nBut not before 5", "Yes\nThanks\nNot Monday", "Yes\nThank you\nStop", "हाँ\nधन्यवाद\nकल नहीं"):
        assert own_words(mail(wish), OURS) == wish  # a wish after the thanks still counts
    assert own_words(mail("Hi,\n\nI was out at 5:30 in 2026.\nCome tomorrow."), OURS) == "Hi,\nI was out at 5:30 in 2026.\nCome tomorrow."


def test_a_mail_without_plain_text():
    page = (
        "<html><head><style>p{color:red}</style></head><body><div>Monday&nbsp;evening<br>Flat 7 &amp; 8</div>"
        f'<div class="gmail_quote">On Fri Dellivery Relay &lt;{OURS}&gt; wrote:<blockquote>When?</blockquote></div></body></html>'
    )
    assert own_words(mail(page, "html"), OURS) == "Monday evening\nFlat 7 & 8"
    assert own_words(EmailMessage(), OURS) == ""


def test_who_wrote_and_whether_a_machine_did():
    assert sender(mail("x")) == "asha@example.org" and sender(EmailMessage()) == ""
    assert not automatic(mail("x")) and not automatic(mail("x", Auto_Submitted="no", In_Reply_To="<a@b>"))
    for header in ({"Auto_Submitted": "auto-replied"}, {"Precedence": "bulk"}, {"X_Autoreply": "yes"}):
        assert automatic(mail("I am away until Monday", **header))
