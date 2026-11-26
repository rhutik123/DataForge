from django.contrib import admin
from .models import GenerationJob, SavedConfiguration, SavedSeed


@admin.register(SavedSeed)
class SavedSeedAdmin(admin.ModelAdmin):
    list_display = ("name", "seed_value", "source_dataset_name", "updated_at")
    search_fields = ("name", "seed_value", "description", "source_dataset_name")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(SavedConfiguration)
class SavedConfigurationAdmin(admin.ModelAdmin):
    list_display = ("name", "mode", "domain", "output_format", "updated_at")
    list_filter = ("mode", "output_format", "domain")
    search_fields = ("name", "description", "template_key")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(GenerationJob)
class GenerationJobAdmin(admin.ModelAdmin):
    list_display = (
        "dataset_name",
        "mode",
        "status",
        "progress_percentage",
        "total_rows",
        "output_format",
        "created_at",
    )
    list_filter = ("status", "mode", "output_format")
    search_fields = ("dataset_name", "id", "error_message")
    readonly_fields = (
        "id",
        "created_at",
        "started_at",
        "completed_at",
        "file_size_bytes",
    )
