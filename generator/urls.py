from django.urls import path
from . import views

app_name = "generator"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("smart/", views.smart_generate, name="smart_generate"),
    path("builder/", views.custom_builder, name="custom_builder"),
    path("relational/", views.relational_project, name="relational_project"),
    path("extend/", views.extend_dataset, name="extend_dataset"),
    path("seeds/", views.seed_library, name="seed_library"),
    path("seeds/create/", views.seed_create, name="seed_create"),
    path("seeds/<uuid:seed_id>/edit/", views.seed_edit, name="seed_edit"),
    path("seeds/<uuid:seed_id>/delete/", views.seed_delete, name="seed_delete"),
    path("history/", views.job_history, name="job_history"),
    path("jobs/<uuid:job_id>/", views.job_detail, name="job_detail"),
    path("jobs/<uuid:job_id>/cancel/", views.job_cancel, name="job_cancel"),
    path("jobs/<uuid:job_id>/delete/", views.job_delete, name="job_delete"),
    path("jobs/<uuid:job_id>/download/", views.job_download, name="job_download"),
    path("jobs/<uuid:job_id>/dictionary/", views.job_dictionary_download, name="job_dictionary_download"),
    path("jobs/<uuid:job_id>/recreate/", views.job_recreate, name="job_recreate"),
    path("jobs/<uuid:job_id>/save-seed/", views.save_seed_from_job, name="save_seed_from_job"),
    path("configs/<uuid:config_id>/load/", views.load_saved_config, name="load_saved_config"),
    path("configs/<uuid:config_id>/delete/", views.delete_saved_config, name="delete_saved_config"),
    path("api/jobs/<uuid:job_id>/status/", views.job_status_api, name="job_status_api"),
    path("api/worker-status/", views.worker_status_api, name="worker_status_api"),
    path("api/templates/<str:template_key>/", views.template_schema_api, name="template_schema_api"),
    path("api/presets/<str:preset_key>/", views.relational_preset_api, name="relational_preset_api"),
]
