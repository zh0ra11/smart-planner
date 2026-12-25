package ru.smartplanner.mobile.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** «Заметки»: список (новые сверху), поиск, фильтр по папке-тегу. */
@Composable
fun NotesScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(title = stringResource(R.string.tab_notes))
        OutlinedTextField(
            value = state.noteQuery,
            onValueChange = vm::onNoteQueryChanged,
            singleLine = true,
            leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
            placeholder = { Text(stringResource(R.string.search_hint)) },
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 4.dp),
        )
        // Горизонтальная лента фильтров: Все / Без тега / папки-теги.
        HorizontalScrollRow(
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
        ) {
            FilterChip(
                selected = state.noteFolder == null,
                onClick = { vm.onNoteFolderSelected(null) },
                label = { Text(stringResource(R.string.folder_all)) },
            )
            FilterChip(
                selected = state.noteFolder == PlannerViewModel.UNTAGGED,
                onClick = { vm.onNoteFolderSelected(PlannerViewModel.UNTAGGED) },
                label = { Text(stringResource(R.string.folder_untagged)) },
            )
            state.noteFolders.forEach { (name, count) ->
                FilterChip(
                    selected = state.noteFolder == name,
                    onClick = { vm.onNoteFolderSelected(name) },
                    label = { Text("# $name · $count") },
                )
            }
        }
        if (state.notes.isEmpty()) {
            Text(
                text = stringResource(R.string.empty_notes),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
            )
        } else {
            LazyColumn(Modifier.fillMaxSize()) {
                items(state.notes, key = { it.id }) { note ->
                    val title = note.title ?: stringResource(R.string.status_untitled)
                    val meta = buildList {
                        note.updatedAt?.let { add(formatStampDay(it)) }
                        note.tags.forEach { add("#$it") }
                    }.joinToString(" · ")
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clickable { vm.openNoteEditor(note.id) }
                            .padding(horizontal = 16.dp, vertical = 10.dp),
                    ) {
                        Text(
                            text = title,
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onBackground,
                        )
                        if (meta.isNotEmpty()) {
                            Text(
                                text = meta,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    HorizontalDivider(
                        color = MaterialTheme.colorScheme.surfaceVariant,
                        modifier = Modifier.padding(start = 16.dp),
                    )
                }
            }
        }
    }
}

/** ISO-timestamp → «дд.мм.гггг»; не разобрал — пустая строка. */
private val stampFormat: DateTimeFormatter =
    DateTimeFormatter.ofPattern("dd.MM.yyyy", java.util.Locale.ROOT)

fun formatStampDay(iso: String): String {
    val moment = runCatching { LocalDateTime.parse(iso) }.getOrNull() ?: return ""
    return moment.format(stampFormat)
}
