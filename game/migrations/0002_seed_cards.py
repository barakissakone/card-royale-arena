from django.db import migrations

SUITS = ["C", "D", "P", "T"]
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]


def seed_cards(apps, schema_editor):
    Card = apps.get_model("game", "Card")
    cartes = [Card(suit=suit, rank=rank) for suit in SUITS for rank in RANKS]
    Card.objects.bulk_create(cartes, ignore_conflicts=True)


def remove_cards(apps, schema_editor):
    Card = apps.get_model("game", "Card")
    Card.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("game", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_cards, remove_cards),
    ]
