{{/*
The prefix for every resource name: the release name. Truncated so that
"<prefix>-server" stays within the 63-character limit for Kubernetes names.
*/}}
{{- define "dnsd.fullname" -}}
{{- .Release.Name | trunc 50 | trimSuffix "-" }}
{{- end }}

{{/*
Labels on every resource.
*/}}
{{- define "dnsd.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{ include "dnsd.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Labels that selectors match on. Each template adds app.kubernetes.io/component
(redis, server or client), so the server Service never selects the Redis or client Pods.
*/}}
{{- define "dnsd.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}
