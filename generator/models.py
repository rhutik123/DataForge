import uuid
from django.db import models


class SavedConfiguration(models.Model):
    """Stores reusable dataset or relational project schemas."""

    MODE_CHOICES = [
        ("smart", "Smart Generation"),
        ("guided", "Guided Custom"),
        ("manual", "Manual Builder"),
        ("relational", "Relational Project"),
        ("extend", "Extend Existing Dataset"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default="smart")
    domain = models.CharField(max_length=100, blank=True)
    template_key = models.CharField(max_length=100, blank=True)
    schema_json = models.JSONField(default=dict)
    seed = models.BigIntegerField(null=True, blank=True)
    locale = models.CharField(max_length=20, default="en_US")
    output_format = models.CharField(max_length=20, default="csv")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_mode_display()})"


class GenerationJob(models.Model):
    """Tracks background synthetic dataset generation jobs."""

    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("running", "Running"),
        ("completed", "Completed"),
        ("failed", "Failed"),
        ("cancelled", "Cancelled"),
    ]

    MODE_CHOICES = SavedConfiguration.MODE_CHOICES

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset_name = models.CharField(max_length=200)
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default="smart")
    configuration = models.JSONField(default=dict)
    saved_config = models.ForeignKey(
        SavedConfiguration,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jobs",
    )
    seed = models.BigIntegerField()
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="queued",
        db_index=True,
    )
    progress_percentage = models.FloatField(default=0.0)
    total_rows = models.BigIntegerField(default=0)
    processed_rows = models.BigIntegerField(default=0)
    table_count = models.IntegerField(default=1)
    column_count = models.IntegerField(default=0)
    output_format = models.CharField(max_length=20, default="csv")
    file_path = models.CharField(max_length=500, blank=True)
    file_size_bytes = models.BigIntegerField(default=0)
    data_dictionary_path = models.CharField(max_length=500, blank=True)
    uploaded_file_path = models.CharField(max_length=500, blank=True)
    preview_json = models.JSONField(default=dict, blank=True)
    quality_summary = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    cancel_requested = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.dataset_name} [{self.status}] ({self.id})"

    @property
    def is_terminal(self) -> bool:
        return self.status in ("completed", "failed", "cancelled")

    @property
    def formatted_size(self) -> str:
        size = self.file_size_bytes or 0
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024 or unit == "GB":
                return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
            size /= 1024.0
        return f"{self.file_size_bytes} B"


class SavedSeed(models.Model):
    """Named, reusable random seeds stored in SQLite for dataset reproducibility."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    seed_value = models.BigIntegerField(unique=True)
    description = models.TextField(blank=True)
    source_dataset_name = models.CharField(max_length=200, blank=True)
    source_job = models.ForeignKey(
        GenerationJob,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="saved_seeds",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.seed_value})"
