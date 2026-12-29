{{- define "movie.name" -}}
{{- printf "%s-movie-api" .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- define "movie.selector" -}}
app.kubernetes.io/name: movie-api
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
{{- define "movie.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: [ALL]
{{- end -}}
