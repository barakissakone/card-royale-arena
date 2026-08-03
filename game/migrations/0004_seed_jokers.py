from django.db import migrations


def seed_jokers(apps, schema_editor):
    Card = apps.get_model("game", "Card")
    Card.objects.get_or_create(suit="JR", rank="F")
    Card.objects.get_or_create(suit="JN", rank="F")


def remove_jokers(apps, schema_editor):
    Card = apps.get_model("game", "Card")
    Card.objects.filter(suit__in=["JR", "JN"], rank="F").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("game", "0003_gamesession_code_gamesession_mise_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_jokers, remove_jokers),
    ]
