package ru.smartplanner.mobile.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R

/** Редактор заметки: тело (первая непустая строка — заголовок) и теги. */
@Composable
fun NoteEditorScreen(vm: PlannerViewModel, noteId: String) {
    val state = vm.state.collectAsStateValue()
    val note = remember(noteId, state.loaded) { vm.noteById(noteId) }
    if (note == null) {
        // Заметку удалили (или импорт заменил данные) — выходим без потерь.
        LaunchedEffect(Unit) { vm.closeEditor() }
        return
    }
    var body by remember(note.id) { mutableStateOf(note.body) }
    var tagsText by remember(note.id) { mutableStateOf(formatTagsForField(note.tags)) }
    var showDeleteConfirm by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize()) {
        Row(modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 6.dp)) {
            IconButton(onClick = { vm.closeEditor() }) {
                Icon(Icons.Filled.ArrowBack, contentDescription = stringResource(R.string.btn_back))
            }
            Text(
                text = stringResource(R.string.editor_note),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
            IconButton(onClick = { showDeleteConfirm = true }) {
                Icon(
                    Icons.Filled.Delete,
                    contentDescription = stringResource(R.string.btn_delete),
                    tint = MaterialTheme.colorScheme.tertiary,
                )
            }
        }
        OutlinedTextField(
            value = body,
            onValueChange = { body = it },
            label = { Text(stringResource(R.string.f_note_body)) },
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        )
        OutlinedTextField(
            value = tagsText,
            onValueChange = { tagsText = it },
            label = { Text(stringResource(R.string.f_tags)) },
            placeholder = { Text(stringResource(R.string.f_tags_hint)) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
        )
        Button(
            onClick = { vm.saveNote(noteId, body, tagsText) },
            modifier = Modifier.fillMaxWidth().padding(16.dp),
        ) {
            Text(stringResource(R.string.btn_save))
        }
    }

    if (showDeleteConfirm) {
        AlertDialog(
            onDismissRequest = { showDeleteConfirm = false },
            title = { Text(stringResource(R.string.confirm_delete_title)) },
            text = { Text(stringResource(R.string.confirm_delete_text)) },
            confirmButton = {
                TextButton(onClick = {
                    showDeleteConfirm = false
                    vm.deleteNote(noteId)
                }) {
                    Text(stringResource(R.string.btn_delete))
                }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteConfirm = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}

/** Формат поля тегов как в desktop: ``(мое, финансы)`` (решётка — метка поля). */
fun formatTagsForField(tags: List<String>): String =
    ru.smartplanner.mobile.data.Note.formatNoteTags(tags)
