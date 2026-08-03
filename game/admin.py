from django.contrib import admin

from .models import Card, GameSession, MoveLog, Player, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "parties_jouees", "victoires", "defaites", "egalites", "jetons")
    search_fields = ("user__username",)


@admin.register(Card)
class CardAdmin(admin.ModelAdmin):
    list_display = ("__str__", "suit", "rank")
    list_filter = ("suit",)


class PlayerInline(admin.TabularInline):
    model = Player
    extra = 0


@admin.register(GameSession)
class GameSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "mise", "statut", "hote", "tour_actuel", "croupier_score", "created_at")
    list_filter = ("statut",)
    inlines = [PlayerInline]


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("user", "game_session", "score", "reste", "a_saute", "resultat")
    list_filter = ("resultat", "a_saute", "reste")


@admin.register(MoveLog)
class MoveLogAdmin(admin.ModelAdmin):
    list_display = ("horodatage", "game_session", "joueur", "action")
    list_filter = ("action",)
    date_hierarchy = "horodatage"
