from __future__ import annotations

from fnmatch import fnmatchcase
import keyword
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
from tempfile import NamedTemporaryFile

from g.persistence import SceneFormatError
from g.project import ProjectConfig, ProjectFormatError
from g.resources import Font
from g.data_assets import (
    DATA_ASSET_SUFFIX,
    DATA_ASSET_TYPE_SUFFIX,
    DataAsset,
    DataAssetFormatError,
    DataAssetLibrary,
    DataAssetType,
)
from imgui_bundle import icons_fontawesome_6, imgui

from ..asset_references import (
    find_asset_references,
    rewrite_data_asset_references,
    rewrite_python_asset_references,
    rewrite_python_module_references,
)
from ..code_editor import open_file_in_editor
from ..panel_support import (
    ASSET_DRAG_PAYLOAD as _ASSET_DRAG_PAYLOAD,
    HIERARCHY_DRAG_PAYLOAD as _HIERARCHY_DRAG_PAYLOAD,
    IMAGE_SUFFIXES as _IMAGE_SUFFIXES,
    AssetPickerTarget as _AssetPickerTarget,
)
from ..prefab import (
    PREFAB_SUFFIX,
    PrefabDocument,
    PrefabExternalReference,
    external_object_references,
)
from ..preferences import AssetBrowserMode
from ..state import EditorSnapshot, new_scene_document
from ..ui import (
    AssetField,
    color as _color,
    flag as _flag,
    icon_button,
)
from .base import EditorPanel
from g.particles import ParticleEffectDefinition, particle_preset


class AssetsPanel(EditorPanel):
    @staticmethod
    def _asset_browser_has_focus() -> bool:
        return imgui.is_window_focused(
            _flag(imgui.FocusedFlags_.root_and_child_windows)
        )

    def _draw_assets(self) -> None:
        if self._begin_panel("Assets"):
            self._asset_item_rects.clear()
            if self._asset_browser_has_focus():
                self._shortcut_context = "assets"
            window_position = imgui.get_window_pos()
            window_size = imgui.get_window_size()
            self._assets_rect = (
                window_position.x,
                window_position.y,
                window_position.x + window_size.x,
                window_position.y + window_size.y,
            )
            if self._asset_panel_clicked():
                self._asset_picker_keep_alive = True
            picker = self._asset_picker
            if picker is not None:
                imgui.text_colored(
                    imgui.ImVec4(0.25, 0.78, 1.0, 1.0),
                    f"Select {picker.label}  -  Esc to cancel",
                )
                if self._asset_field_clearable(picker.field_id):
                    imgui.same_line()
                    if imgui.button("None##asset-picker-none"):
                        try:
                            self._clear_asset(picker)
                        except (ValueError, SceneFormatError) as error:
                            self.state.error = str(error)
            else:
                imgui.text_disabled(str(self.state.asset_root))
            imgui.same_line()
            if icon_button(
                icons_fontawesome_6.ICON_FA_PLUS,
                "asset-actions",
                "Asset actions",
            ):
                imgui.open_popup("Asset Actions")
            if imgui.begin_popup("Asset Actions"):
                if imgui.menu_item("New Folder", "", False)[0]:
                    self._begin_create_named_asset("folder")
                if imgui.menu_item("New Python Script", "", False)[0]:
                    self._begin_create_python_script()
                if imgui.menu_item("New Scene", "", False)[0]:
                    self._begin_create_named_asset("scene")
                if imgui.menu_item("New Particle Effect", "", False)[0]:
                    self._begin_create_named_asset("particle")
                if imgui.menu_item("New Data Asset Type", "", False)[0]:
                    self._begin_create_data_asset_type()
                self._draw_create_data_asset_menu()
                if imgui.menu_item(
                    "Paste",
                    "Cmd/Ctrl+V",
                    False,
                    self._asset_clipboard is not None,
                )[0]:
                    self._paste_asset(self._selected_asset_directory)
                if imgui.menu_item("Refresh", "", False)[0]:
                    self._refresh_assets()
                imgui.end_popup()
            imgui.separator()
            available = imgui.get_content_region_avail()
            self._draw_asset_browser_toolbar(available.x)
            if (
                not self._asset_search.strip()
                and self._asset_browser_mode == "browse"
            ):
                self._draw_asset_browse_navigation()
            available = imgui.get_content_region_avail()
            preview_width = min(
                260.0,
                max(150.0, available.x * 0.36),
            )
            browser_width = max(
                120.0,
                available.x
                - preview_width
                - imgui.get_style().item_spacing.x,
            )
            if imgui.begin_child(
                "##asset-tree",
                imgui.ImVec2(browser_width, available.y),
            ):
                if self._asset_search.strip():
                    self._draw_asset_search_results()
                elif self._asset_browser_mode == "browse":
                    self._draw_asset_browse_contents()
                else:
                    self._draw_asset_directory_contents(
                        self.state.asset_root
                    )
                available_space = imgui.get_content_region_avail()
                imgui.invisible_button(
                    "##asset-empty-space",
                    imgui.ImVec2(
                        max(1.0, available_space.x),
                        max(1.0, available_space.y),
                    ),
                )
                self._draw_asset_context_menu(
                    None,
                    empty_directory=self._asset_file_drop_directory(),
                )
                drop_directory = self._asset_file_drop_directory()
                self._accept_asset_folder_drop(drop_directory)
                self._accept_prefab_hierarchy_drop(drop_directory)
            imgui.end_child()
            imgui.same_line()
            if imgui.begin_child(
                "##asset-preview",
                imgui.ImVec2(0, available.y),
                _flag(imgui.ChildFlags_.borders),
            ):
                self._draw_asset_preview()
            imgui.end_child()
            if picker is not None:
                draw_list = imgui.get_window_draw_list()
                draw_list.add_rect(
                    imgui.ImVec2(
                        self._assets_rect[0] + 1,
                        self._assets_rect[1] + 1,
                    ),
                    imgui.ImVec2(
                        self._assets_rect[2] - 1,
                        self._assets_rect[3] - 1,
                    ),
                    _color(60, 196, 255),
                    thickness=2.5,
                )
        imgui.end()

    @staticmethod
    def _asset_panel_clicked() -> bool:
        return imgui.is_window_hovered(
            _flag(imgui.HoveredFlags_.child_windows)
        ) and imgui.is_mouse_clicked(
            _flag(imgui.MouseButton_.left)
        )

    def _draw_asset_browser_toolbar(self, width: float) -> None:
        self._asset_search = self._draw_asset_search_box(
            self._asset_search,
            "asset-search",
            width - 72.0,
            focus=self._asset_search_focus_pending,
        )
        self._asset_search_focus_pending = False
        imgui.same_line()
        if icon_button(
            icons_fontawesome_6.ICON_FA_FOLDER_TREE,
            "asset-browser-tree",
            "Tree view",
            selected=self._asset_browser_mode == "tree",
        ):
            self._set_asset_browser_mode("tree")
        imgui.same_line()
        if icon_button(
            icons_fontawesome_6.ICON_FA_LIST,
            "asset-browser-browse",
            "Browse view",
            selected=self._asset_browser_mode == "browse",
        ):
            self._set_asset_browser_mode("browse")

    @staticmethod
    def _draw_asset_search_box(
        value: str,
        identifier: str,
        width: float,
        *,
        focus: bool = False,
    ) -> str:
        imgui.text_disabled(
            icons_fontawesome_6.ICON_FA_MAGNIFYING_GLASS
        )
        imgui.same_line()
        if focus:
            imgui.set_keyboard_focus_here()
        clear_width = 28.0 if value else 0.0
        imgui.set_next_item_width(
            max(80.0, width - clear_width - 24.0)
        )
        _, value = imgui.input_text(
            f"##{identifier}",
            value,
        )
        if (
            imgui.is_item_active()
            and imgui.is_key_pressed(imgui.Key.escape)
        ):
            value = ""
        if value:
            imgui.same_line()
            if icon_button(
                icons_fontawesome_6.ICON_FA_XMARK,
                f"clear-{identifier}",
                "Clear asset search",
            ):
                value = ""
        return value

    def _set_asset_browser_mode(
        self,
        mode: AssetBrowserMode,
    ) -> None:
        if mode == self._asset_browser_mode:
            return
        self._asset_browser_mode = mode
        if (
            mode == "browse"
            and self._selected_asset_directory.is_dir()
            and self._selected_asset_directory.is_relative_to(
                self.state.asset_root
            )
        ):
            self._asset_browser_directory = (
                self._selected_asset_directory
            )
        self._preferences.asset_browser_mode = mode
        if self._preferences_path is None:
            return
        try:
            self._preferences.save(self._preferences_path)
        except OSError as error:
            self.state.error = (
                f"Could not save editor settings: {error}"
            )

    @staticmethod
    def _asset_matches_search(
        path: Path,
        query: str,
        asset_root: Path,
    ) -> bool:
        terms = query.casefold().split()
        if not terms:
            return True
        relative = path.relative_to(asset_root).as_posix().casefold()
        name = path.name.casefold()
        for term in terms:
            if any(character in term for character in "*?["):
                candidate = relative if "/" in term else name
                matched = fnmatchcase(candidate, term)
                if (
                    not matched
                    and term.startswith("**/")
                ):
                    matched = fnmatchcase(candidate, term[3:])
                if not matched:
                    return False
            elif term not in relative:
                return False
        return True

    def _draw_asset_search_results(self) -> None:
        query = self._asset_search.strip()
        matches = tuple(
            path
            for path in self._asset_files
            if self._asset_matches_search(
                path,
                query,
                self.state.asset_root,
            )
        )
        imgui.text_disabled(
            f"{len(matches)} result{'' if len(matches) == 1 else 's'}"
        )
        if not matches:
            imgui.text_disabled(
                f'No assets match "{query}"'
            )
            return
        for path in matches:
            self._draw_asset_file(
                path,
                label=path.relative_to(
                    self.state.asset_root
                ).as_posix(),
            )

    def _draw_asset_browse_navigation(self) -> None:
        directory = self._asset_browser_directory
        root = self.state.asset_root
        if not directory.is_dir() or not directory.is_relative_to(root):
            directory = root
            self._asset_browser_directory = root
            self._asset_browser_back.clear()
        imgui.begin_disabled(not self._asset_browser_back)
        if icon_button(
            icons_fontawesome_6.ICON_FA_ARROW_LEFT,
            "asset-browser-back",
            "Back",
        ):
            self._navigate_asset_back()
            directory = self._asset_browser_directory
        imgui.end_disabled()
        imgui.same_line()
        imgui.begin_disabled(directory == root)
        if icon_button(
            icons_fontawesome_6.ICON_FA_ARROW_UP,
            "asset-browser-up",
            "Up one folder",
        ):
            self._navigate_asset_directory(directory.parent)
            directory = self._asset_browser_directory
        imgui.end_disabled()
        imgui.same_line()
        self._draw_asset_breadcrumbs(
            directory,
            imgui.get_content_region_avail().x,
        )
        imgui.separator()

    def _draw_asset_browse_contents(self) -> None:
        directory = self._asset_browser_directory
        for child in self._asset_directories:
            if child.parent == directory:
                self._draw_asset_browse_directory(child)
        for path in self._asset_files:
            if path.parent == directory:
                self._draw_asset_file(path)

    def _draw_asset_breadcrumbs(
        self,
        directory: Path,
        available_width: float,
        *,
        picker: bool = False,
    ) -> None:
        targets = self._asset_breadcrumb_targets(
            directory,
            available_width,
        )
        for index, (target, label) in enumerate(targets):
            if index:
                imgui.same_line()
                imgui.text_disabled("/")
                imgui.same_line()
            if target is None:
                imgui.text_disabled("...")
                continue
            icon = (
                icons_fontawesome_6.ICON_FA_HOUSE
                if target == self.state.asset_root
                else icons_fontawesome_6.ICON_FA_FOLDER
            )
            if imgui.button(
                f"{icon} {label}##"
                f"{'picker' if picker else 'asset'}-breadcrumb-{target}"
            ):
                if picker:
                    self._navigate_asset_picker_directory(target)
                else:
                    self._navigate_asset_directory(target)
            if not picker:
                self._accept_asset_folder_drop(target)
                self._accept_prefab_hierarchy_drop(target)

    def _asset_breadcrumb_targets(
        self,
        directory: Path,
        available_width: float,
    ) -> tuple[tuple[Path | None, str], ...]:
        root = self.state.asset_root
        parts = directory.relative_to(root).parts
        targets: tuple[tuple[Path | None, str], ...] = (
            (root, "Assets"),
        ) + tuple(
            (
                root.joinpath(*parts[: index + 1]),
                part,
            )
            for index, part in enumerate(parts)
        )
        if (
            self._asset_breadcrumb_width(targets) <= available_width
            or len(targets) <= 2
        ):
            return targets

        tail = [targets[-1]]
        for target in reversed(targets[1:-1]):
            candidate = (
                targets[0],
                (None, "..."),
                target,
                *reversed(tail),
            )
            if self._asset_breadcrumb_width(candidate) > available_width:
                break
            tail.append(target)
        tail.reverse()
        return (targets[0], (None, "..."), *tail)

    def _asset_breadcrumb_width(
        self,
        targets: tuple[tuple[Path | None, str], ...],
    ) -> float:
        style = imgui.get_style()
        width = 0.0
        for index, (target, label) in enumerate(targets):
            if index:
                width += (
                    imgui.calc_text_size("/").x
                    + style.item_spacing.x * 2
                )
            if target is None:
                width += imgui.calc_text_size("...").x
                continue
            icon = (
                icons_fontawesome_6.ICON_FA_HOUSE
                if target == self.state.asset_root
                else icons_fontawesome_6.ICON_FA_FOLDER
            )
            width += (
                imgui.calc_text_size(f"{icon} {label}").x
                + style.frame_padding.x * 2
            )
        return width

    def _draw_asset_browse_directory(self, directory: Path) -> None:
        clicked, double_clicked, item_minimum, item_maximum = (
            self._draw_asset_folder_row(
                directory,
                directory == self._selected_asset_directory,
                "asset-browse-dir",
            )
        )
        if clicked:
            self._selected_asset_directory = directory
            self._selected_asset = None
        if double_clicked:
            self._navigate_asset_directory(directory)
        self._draw_asset_context_menu(directory)
        self._draw_inline_rename(
            "asset",
            str(directory),
            directory.name,
            item_minimum,
            item_maximum,
        )
        self._accept_asset_folder_drop(directory)
        self._accept_prefab_hierarchy_drop(directory)

    def _draw_asset_folder_row(
        self,
        directory: Path,
        selected: bool,
        identifier: str,
    ) -> tuple[bool, bool, imgui.ImVec2, imgui.ImVec2]:
        clicked, _ = imgui.selectable(
            f"{icons_fontawesome_6.ICON_FA_FOLDER}  "
            f"{directory.name}##{identifier}-{directory}",
            selected,
            _flag(imgui.SelectableFlags_.allow_double_click),
        )
        double_clicked = self._asset_row_double_clicked()
        return (
            clicked,
            double_clicked,
            imgui.get_item_rect_min(),
            imgui.get_item_rect_max(),
        )

    @staticmethod
    def _asset_row_double_clicked() -> bool:
        button = _flag(imgui.MouseButton_.left)
        if not imgui.is_item_hovered() or not imgui.is_mouse_clicked(button):
            return False
        click_count = imgui.get_mouse_clicked_count(button)
        return click_count >= 2 and click_count % 2 == 0

    def _navigate_asset_directory(self, directory: Path) -> None:
        directory = directory.resolve()
        directory.relative_to(self.state.asset_root)
        if not directory.is_dir():
            raise ValueError("asset browser destination must be a folder")
        if directory == self._asset_browser_directory:
            return
        self._asset_browser_back.append(
            self._asset_browser_directory
        )
        self._asset_browser_directory = directory
        self._selected_asset_directory = directory
        self._selected_asset = None

    def _navigate_asset_back(self) -> None:
        while self._asset_browser_back:
            directory = self._asset_browser_back.pop()
            if directory.is_dir():
                self._asset_browser_directory = directory
                self._selected_asset_directory = directory
                self._selected_asset = None
                return

    def _draw_asset_directory(
        self,
        directory: Path,
        label: str,
        *,
        default_open: bool = False,
    ) -> None:
        flags = (
            _flag(imgui.TreeNodeFlags_.open_on_arrow)
            | _flag(imgui.TreeNodeFlags_.span_avail_width)
        )
        if directory == self._selected_asset_directory:
            flags |= _flag(imgui.TreeNodeFlags_.selected)
        if default_open:
            imgui.set_next_item_open(
                True,
                _flag(imgui.Cond_.once),
            )
        opened = imgui.tree_node_ex(
            f"{label}##asset-dir-{directory}",
            flags,
        )
        item_minimum = imgui.get_item_rect_min()
        item_maximum = imgui.get_item_rect_max()
        if imgui.is_item_clicked() and not imgui.is_item_toggled_open():
            self._selected_asset_directory = directory
            self._selected_asset = None
        self._draw_asset_context_menu(directory)
        self._accept_asset_folder_drop(directory)
        self._accept_prefab_hierarchy_drop(directory)
        if directory != self.state.asset_root:
            self._draw_inline_rename(
                "asset",
                str(directory),
                directory.name,
                item_minimum,
                item_maximum,
            )
        if not opened:
            return
        self._draw_asset_directory_contents(directory)
        imgui.tree_pop()

    def _draw_asset_directory_contents(self, directory: Path) -> None:
        for child in self._asset_directories:
            if child.parent == directory:
                self._draw_asset_directory(child, child.name)
        for path in self._asset_files:
            if path.parent == directory:
                self._draw_asset_file(path)

    def _draw_asset_file(
        self,
        path: Path,
        *,
        label: str | None = None,
    ) -> None:
        picker = self._asset_picker
        compatible = (
            picker is None
            or self._asset_matches_kind(path, picker.kind)
        )
        imgui.begin_disabled(not compatible)
        clicked, _ = imgui.selectable(
            f"{self._asset_icon(path)}  "
            f"{label or path.name}##asset-{path}",
            path in self._selected_assets or path == self._selected_asset,
            _flag(imgui.SelectableFlags_.allow_double_click),
        )
        double_clicked = self._asset_row_double_clicked()
        item_minimum = imgui.get_item_rect_min()
        item_maximum = imgui.get_item_rect_max()
        self._asset_item_rects[path] = (
            item_minimum.x,
            item_minimum.y,
            item_maximum.x,
            item_maximum.y,
        )
        if clicked or double_clicked:
            io = imgui.get_io()
            self._select_asset(path, additive=io.key_ctrl or io.key_super, range_select=io.key_shift)
            if picker is not None:
                try:
                    self._assign_asset_picker(path)
                except (ValueError, SceneFormatError) as error:
                    self.state.error = str(error)
            elif double_clicked:
                if self._is_scene_asset(path) or self._is_particle_asset(path):
                    self._open_asset(path)
                elif (
                    path.suffix.lower() in _IMAGE_SUFFIXES
                    and self.state.selected_layer is not None
                    and self.state.selected_layer.get(
                        "type",
                        "object",
                    )
                    == "object"
                ):
                    self._add_sprite_from_selected_asset()
        renaming = self._is_renaming("asset", str(path))
        self._draw_inline_rename(
            "asset",
            str(path),
            path.name,
            item_minimum,
            item_maximum,
        )
        if compatible and not renaming:
            self._draw_asset_drag_source(path)
        imgui.end_disabled()
        if not compatible and imgui.is_item_hovered(
            _flag(imgui.HoveredFlags_.allow_when_disabled)
        ):
            imgui.set_tooltip(
                f"This field requires {picker.label}"
                if picker is not None
                else "Incompatible asset"
            )
        self._draw_asset_context_menu(path)
        self._accept_asset_file_drop()
        if path.name.endswith(PREFAB_SUFFIX):
            self._accept_prefab_hierarchy_drop(path)

    @staticmethod
    def _asset_icon(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in _IMAGE_SUFFIXES:
            return icons_fontawesome_6.ICON_FA_FILE_IMAGE
        if suffix == ".py":
            return icons_fontawesome_6.ICON_FA_FILE_CODE
        if suffix in {".wav", ".mp3", ".ogg", ".flac"}:
            return icons_fontawesome_6.ICON_FA_FILE_AUDIO
        if suffix in {".ttf", ".otf", ".woff", ".woff2"}:
            return icons_fontawesome_6.ICON_FA_FONT
        if suffix == ".json":
            return icons_fontawesome_6.ICON_FA_FILE_LINES
        return icons_fontawesome_6.ICON_FA_FILE

    def _accept_asset_file_drop(self) -> None:
        self._accept_asset_folder_drop(
            self._asset_file_drop_directory()
        )

    def _asset_file_drop_directory(self) -> Path:
        return (
            self._asset_browser_directory
            if self._asset_browser_mode == "browse"
            else self.state.asset_root
        )

    def _draw_asset_context_menu(
        self,
        path: Path | None,
        *,
        empty_directory: Path | None = None,
    ) -> None:
        popup_id = (
            "empty"
            if path is None
            else str(path)
        )
        if not imgui.begin_popup_context_item(
            f"##asset-context-{popup_id}"
        ):
            return
        self._shortcut_context = "assets"
        target_directory = (
            path
            if path is not None and path.is_dir()
            else path.parent
            if path is not None
            else empty_directory or self._selected_asset_directory
        )
        if path is None or path.is_dir():
            self._selected_asset = None
            self._selected_asset_directory = target_directory
        else:
            self._selected_asset = path
            self._selected_asset_directory = path.parent
        if path is not None and path.is_file():
            action_label = (
                "Load Scene"
                if self._is_scene_asset(path)
                else "Open in VSCode"
                if path.suffix.lower() == ".py"
                else "Open"
            )
            if imgui.menu_item(action_label, "", False)[0]:
                self._open_asset(path)
            if path.suffix.lower() == ".py":
                project = self.project
                try:
                    module = (
                        project.module_for_path(path)
                        if project is not None
                        else None
                    )
                except ProjectFormatError:
                    module = None
                registered = (
                    module in project.script_modules
                    if project is not None and module is not None
                    else False
                )
                label = (
                    "Unregister Project Script"
                    if registered
                    else "Register Project Script"
                )
                if imgui.menu_item(label, "", False)[0]:
                    if registered:
                        self._unregister_project_script(path)
                    else:
                        self._register_project_script(path)
            imgui.separator()
        if imgui.begin_menu("Create"):
            if imgui.menu_item("Folder", "", False)[0]:
                self._begin_create_named_asset("folder")
            if imgui.menu_item("Python Script", "", False)[0]:
                self._begin_create_python_script()
            if imgui.menu_item("Scene", "", False)[0]:
                self._begin_create_named_asset("scene")
            if imgui.menu_item("Particle Effect", "", False)[0]:
                self._begin_create_named_asset("particle")
            if imgui.menu_item("Data Asset Type", "", False)[0]:
                self._begin_create_data_asset_type()
            self._draw_create_data_asset_menu()
            imgui.end_menu()
        if path is not None and path != self.state.asset_root:
            if imgui.menu_item("Rename", "", False)[0]:
                self._begin_rename("asset", str(path), path.name)
            if imgui.menu_item("Copy", "Cmd/Ctrl+C", False)[0]:
                self._copy_asset(path)
            if imgui.menu_item("Duplicate", "Cmd/Ctrl+D", False)[0]:
                self._duplicate_asset(path)
        if imgui.menu_item(
            "Paste",
            "Cmd/Ctrl+V",
            False,
            self._asset_clipboard is not None,
        )[0]:
            self._paste_asset(target_directory)
        if path is not None:
            imgui.separator()
            if (
                path != self.state.asset_root
                and imgui.menu_item("Delete", "Delete", False)[0]
            ):
                self._request_delete_asset(path)
            if imgui.menu_item("Reveal in Finder", "", False)[0]:
                self._reveal_asset(path)
        else:
            imgui.separator()
            if imgui.menu_item("Refresh", "", False)[0]:
                self._refresh_assets()
        imgui.end_popup()

    def _draw_asset_drag_source(self, path: Path) -> None:
        if not imgui.begin_drag_drop_source():
            return
        self._asset_drag_path = path
        self._asset_drag_paths = (
            tuple(asset for asset in self._asset_files if asset in self._selected_assets)
            if path in self._selected_assets else (path,)
        )
        imgui.set_drag_drop_payload_py_id(_ASSET_DRAG_PAYLOAD, 1)
        imgui.text(f"{len(self._asset_drag_paths)} assets" if len(self._asset_drag_paths) > 1 else path.name)
        imgui.end_drag_drop_source()

    def _accept_asset_folder_drop(self, directory: Path) -> None:
        if not imgui.begin_drag_drop_target():
            return
        payload = imgui.accept_drag_drop_payload_py_id(_ASSET_DRAG_PAYLOAD)
        if payload is not None:
            try:
                self._move_assets(self._asset_drag_paths, directory)
            except (OSError, ValueError, SceneFormatError) as error:
                self.state.error = str(error)
            finally:
                self._asset_drag_path = None
                self._asset_drag_paths = ()
        imgui.end_drag_drop_target()

    def _select_asset(self, path: Path, *, additive: bool = False, range_select: bool = False) -> None:
        anchor = self._asset_selection_anchor
        if range_select and anchor is not None and anchor.parent == path.parent:
            siblings = [asset for asset in self._asset_files if asset.parent == path.parent]
            if path in siblings and anchor in siblings:
                start, end = sorted((siblings.index(path), siblings.index(anchor)))
                self._selected_assets = set(siblings[start:end + 1])
        elif additive:
            if path in self._selected_assets:
                self._selected_assets.remove(path)
            else:
                self._selected_assets.add(path)
        else:
            self._selected_assets = {path}
        if not range_select:
            self._asset_selection_anchor = path
        self._selected_asset = (
            next((asset for asset in reversed(self._asset_files) if asset in self._selected_assets), None)
            if additive and path not in self._selected_assets else path
        )

    def _activate_scene_inspector(self) -> None:
        self._selected_asset = None
        self._selected_assets.clear()
        self._asset_selection_anchor = None

    def _accept_prefab_hierarchy_drop(self, target: Path) -> None:
        if not imgui.begin_drag_drop_target():
            return
        payload = imgui.accept_drag_drop_payload_py_id(
            _HIERARCHY_DRAG_PAYLOAD
        )
        if payload is not None:
            try:
                if target.is_dir():
                    record = self.state.selected_prefab_record
                    if record is None:
                        raise ValueError(
                            "select one game object or UI view "
                            "to create a prefab"
                        )
                    name = str(record.get("name") or "Prefab")
                    safe_name = "".join(
                        character
                        for character in name
                        if character not in '<>:"/\\|?*'
                    ).strip() or "Game Object"
                    destination = self._unique_asset_destination(
                        target / f"{safe_name}{PREFAB_SUFFIX}"
                    )
                else:
                    destination = target
                self._request_write_selected_prefab(destination)
            except (OSError, ValueError, SceneFormatError) as error:
                self.state.error = str(error)
            finally:
                self._hierarchy_drag_identifier = None
        imgui.end_drag_drop_target()

    def _request_write_selected_prefab(self, destination: Path) -> None:
        record = self.state.selected_prefab_record
        if record is None:
            raise ValueError("select exactly one game object or UI view")
        references = (
            external_object_references(record)
            if record.get("type") != "ui"
            else ()
        )
        if not references:
            self._write_selected_prefab(destination)
            return
        self._pending_prefab_write = (destination, references)
        self._popup_to_open = "Create Prefab"

    def _draw_prefab_external_references_modal(self) -> None:
        opened, _ = imgui.begin_popup_modal(
            "Create Prefab",
            None,
            _flag(imgui.WindowFlags_.always_auto_resize),
        )
        if not opened:
            return
        pending = self._pending_prefab_write
        if pending is None:
            imgui.close_current_popup()
            imgui.end_popup()
            return
        destination, references = pending
        imgui.text_wrapped(
            "This object references scene objects outside its hierarchy. "
            "The reusable prefab will leave these fields unassigned."
        )
        imgui.spacing()
        target_names = {
            str(record.get("id")): str(
                record.get("name") or record.get("id") or "GameObject"
            )
            for record in self.state.records
            if isinstance(record.get("id"), str)
        }
        for reference in references:
            target = target_names.get(reference.target, reference.target)
            imgui.bullet_text(f"{reference.label} -> {target}")
        imgui.spacing()
        imgui.text_wrapped(
            "The current scene instance keeps these values as overrides. "
            "New instances must assign them before entering Play mode."
        )
        if imgui.button("Create Prefab"):
            try:
                self._write_selected_prefab(destination)
            except (OSError, ValueError, SceneFormatError) as error:
                self.state.error = str(error)
            else:
                self._pending_prefab_write = None
                imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("Cancel"):
            self._pending_prefab_write = None
            imgui.close_current_popup()
        imgui.end_popup()

    def _write_selected_prefab(self, destination: Path) -> Path:
        record = self.state.selected_prefab_record
        if record is None:
            raise ValueError("select exactly one game object or UI view")
        if (
            record.get("type") != "ui"
            and len(self.state.selected_ids) != 1
        ):
            raise ValueError("select exactly one game object")
        destination = destination.resolve()
        destination.relative_to(self.state.asset_root)
        existing = (
            PrefabDocument.read(destination)
            if destination.is_file()
            else None
        )
        before = self.state.begin_history_change()
        old_bytes = (
            destination.read_bytes()
            if destination.is_file()
            else None
        )
        prefab = self.state.prefab_document_for_record(record, existing)
        prefab.write(destination)
        source = destination.relative_to(
            self.state.asset_root
        ).as_posix()
        if existing is None:
            self.state.link_selected_to_prefab(prefab, source)
        else:
            self.state.refresh_prefab_instances(
                prefab,
                source,
                record_history=False,
            )
        new_bytes = destination.read_bytes()
        if old_bytes is None:
            self._commit_created_assets(
                (destination,),
                f"Created prefab {destination.name}",
                before,
            )
        else:
            def undo_write() -> None:
                self._replace_asset_bytes(destination, old_bytes)

            def redo_write() -> None:
                self._replace_asset_bytes(destination, new_bytes)

            self.state.commit_history_change(
                f"Updated prefab {destination.name}",
                before,
                undo_effect=undo_write,
                redo_effect=redo_write,
            )
        self._selected_asset = destination
        self._selected_asset_directory = destination.parent
        self._refresh_assets()
        self.preview.reload()
        return destination

    @staticmethod
    def _replace_asset_bytes(path: Path, content: bytes) -> None:
        with NamedTemporaryFile(
            "wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary.write(content)
            temporary_path = Path(temporary.name)
        temporary_path.replace(path)

    def _apply_selected_prefab(self) -> None:
        metadata = self.state.selected_prefab_metadata
        if metadata is None:
            return
        source = metadata.get("source")
        if not isinstance(source, str):
            self.state.error = "Prefab source is missing"
            return
        try:
            self._write_selected_prefab(self.state.asset_root / source)
        except (OSError, ValueError, SceneFormatError) as error:
            self.state.error = str(error)

    def _draw_asset_preview(self) -> None:
        self._draw_asset_path_preview(self._selected_asset)

    def _draw_asset_path_preview(
        self,
        selected: Path | None,
    ) -> None:
        if selected is None:
            imgui.text_disabled("Select an asset to preview it")
            return
        try:
            relative = selected.relative_to(self.state.asset_root)
        except ValueError:
            imgui.text_disabled("Asset is outside the project")
            return
        imgui.text_wrapped(relative.as_posix())
        imgui.separator()
        if self._asset_matches_kind(selected, "font"):
            try:
                font = Font(selected, presentation_enabled=False)
            except (OSError, ValueError) as error:
                self.state.error = f"Could not preview font: {error}"
                return
            imgui.text(f"Family: {font.family}")
            imgui.text(f"Style: {font.style}")
            return
        if selected.suffix.lower() not in _IMAGE_SUFFIXES:
            imgui.text_disabled(selected.suffix.lower() or "File")
            return
        try:
            texture = self._atlas_texture(relative.as_posix())
        except (OSError, ValueError) as error:
            self.state.error = f"Could not preview asset: {error}"
            return
        available = imgui.get_content_region_avail()
        scale = min(
            1.0,
            max(0.01, available.x / texture.width),
            max(0.01, max(1.0, available.y - 32) / texture.height),
        )
        texture_id = texture.id
        if texture_id is not None:
            imgui.image(
                imgui.ImTextureRef(texture_id),
                imgui.ImVec2(
                    max(1.0, texture.width * scale),
                    max(1.0, texture.height * scale),
                ),
                imgui.ImVec2(0, 1),
                imgui.ImVec2(1, 0),
            )
        imgui.text_disabled(f"{texture.width} x {texture.height}")

    def _scan_assets(
        self,
    ) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
        root = self.state.asset_root
        if not root.is_dir():
            raise OSError(f"asset folder does not exist: {root}")
        directories: list[Path] = []
        files: list[Path] = []
        for current, directory_names, file_names in os.walk(root):
            directory_names[:] = [
                name
                for name in directory_names
                if not name.startswith(".") and name != "__pycache__"
            ]
            base = Path(current)
            directories.extend(base / name for name in directory_names)
            files.extend(
                base / name
                for name in file_names
                if not name.startswith(".")
            )
        return tuple(sorted(directories)), tuple(sorted(files))

    def _refresh_assets(self) -> None:
        try:
            scan = self._scan_assets()
        except OSError as error:
            self._asset_scan = None
            self._asset_file_stamps = {}
            self._asset_directories = ()
            self._asset_files = ()
            self.state.error = f"Could not scan assets: {error}"
            return
        self._apply_asset_scan(scan)

    def _poll_asset_changes(self) -> bool:
        """Refresh asset entries and reload externally modified images."""
        try:
            scan = self._scan_assets()
        except OSError:
            return False
        stamps = self._scan_asset_stamps(scan[1])
        modified = tuple(
            path
            for path, stamp in stamps.items()
            if (
                path in self._asset_file_stamps
                and self._asset_file_stamps[path] != stamp
            )
        )
        if scan == self._asset_scan and stamps == self._asset_file_stamps:
            return False
        self._apply_asset_scan(scan, stamps=stamps)
        changed_images = tuple(
            path
            for path in modified
            if path.suffix.lower() in _IMAGE_SUFFIXES
        )
        if changed_images:
            game = self.preview.game
            if game is not None:
                for path in changed_images:
                    game.resources.unload(path)
            self.preview.reload()
            names = ", ".join(path.name for path in changed_images[:3])
            if len(changed_images) > 3:
                names += f", and {len(changed_images) - 3} more"
            self.state.status = f"Reloaded changed image assets: {names}"
        return True

    @staticmethod
    def _scan_asset_stamps(
        files: tuple[Path, ...],
    ) -> dict[Path, tuple[int, int]]:
        stamps: dict[Path, tuple[int, int]] = {}
        for path in files:
            try:
                status = path.stat()
            except OSError:
                continue
            stamps[path] = status.st_mtime_ns, status.st_size
        return stamps

    def _apply_asset_scan(
        self,
        scan: tuple[tuple[Path, ...], tuple[Path, ...]],
        *,
        stamps: dict[Path, tuple[int, int]] | None = None,
    ) -> None:
        self._asset_scan = scan
        directories, files = scan
        self._asset_file_stamps = (
            self._scan_asset_stamps(files)
            if stamps is None
            else stamps
        )
        self._asset_directories = directories
        self._asset_files = files
        self._selected_assets.intersection_update(files)
        if not self._selected_asset_directory.is_dir():
            self._selected_asset_directory = self.state.asset_root
        if (
            not self._asset_browser_directory.is_dir()
            or not self._asset_browser_directory.is_relative_to(
                self.state.asset_root
            )
        ):
            self._asset_browser_directory = self.state.asset_root
            self._asset_browser_back.clear()
        if (
            self._selected_asset is not None
            and not self._selected_asset.exists()
        ):
            self._selected_asset = None

    def _create_asset_folder(self, name: str | None = None) -> Path:
        before = self.state.begin_history_change()
        directory = (
            self._unique_asset_destination(
                self._selected_asset_directory / "New Folder"
            )
            if name is None
            else self._new_asset_destination(name)
        )
        directory.mkdir()
        self._commit_created_assets(
            (directory,),
            "Created asset folder",
            before,
        )
        self._selected_asset_directory = directory
        self._refresh_assets()
        self.state.status = f"Created asset folder {directory.name}"
        return directory

    def _rename_asset(self, source: Path, name: str) -> Path:
        source = source.resolve()
        source.relative_to(self.state.asset_root)
        if source == self.state.asset_root:
            raise ValueError("the asset root cannot be renamed")
        if name == source.name:
            self.state.status = f"Asset name unchanged: {name}"
            return source
        before = self.state.begin_history_change()
        destination = source.with_name(name)
        if destination.exists():
            raise ValueError(f"asset already exists: {name}")
        old_relative = source.relative_to(self.state.asset_root)
        new_relative = destination.relative_to(self.state.asset_root)
        selected_asset = self._selected_asset
        selected_directory = self._selected_asset_directory
        project_before = self.project
        module_move = self._moved_script_module(
            project_before,
            source,
            destination,
        )
        project_after = self._project_with_moved_script(
            project_before,
            source,
            destination,
        )
        project_before_bytes = (
            project_before.path.read_bytes()
            if project_before is not None and project_before.path.is_file()
            else None
        )
        open_filename = (
            self.state.filename.resolve()
            if self.state.filename is not None
            else None
        )
        renamed_open_filename = (
            destination if open_filename == source else None
        )
        source.rename(destination)
        reference_rewrites = []
        try:
            self.state.rename_asset_references(
                old_relative.as_posix(),
                new_relative.as_posix(),
                record_history=False,
            )
            reference_rewrites.extend(
                rewrite_data_asset_references(
                    self.state.asset_root,
                    old_relative.as_posix(),
                    new_relative.as_posix(),
                    excluded_paths=(
                        (renamed_open_filename or open_filename,)
                        if renamed_open_filename is not None
                        or open_filename is not None
                        else ()
                    ),
                )
            )
            python_result = rewrite_python_asset_references(
                self.state.asset_root,
                old_relative.as_posix(),
                new_relative.as_posix(),
            )
            reference_rewrites.extend(python_result.rewrites)
            if module_move is not None:
                reference_rewrites.extend(
                    rewrite_python_module_references(
                        self.state.asset_root,
                        *module_move,
                    )
                )
            if project_after is not None and project_after != project_before:
                project_after.write()
                self.project = project_after
            if renamed_open_filename is not None:
                self.state.filename = renamed_open_filename
        except Exception:
            for rewrite in reversed(reference_rewrites):
                self._replace_asset_bytes(rewrite.path, rewrite.before)
            self.state.rename_asset_references(
                new_relative.as_posix(),
                old_relative.as_posix(),
                record_history=False,
            )
            destination.rename(source)
            if project_before is not None:
                if project_before_bytes is None:
                    project_before.path.unlink(missing_ok=True)
                else:
                    project_before.path.write_bytes(project_before_bytes)
                self.project = project_before
            self.state.filename = open_filename
            raise
        project_after_bytes = (
            project_after.path.read_bytes()
            if project_after is not None and project_after.path.is_file()
            else None
        )

        def undo_rename() -> None:
            for rewrite in reversed(reference_rewrites):
                self._replace_asset_bytes(rewrite.path, rewrite.before)
            destination.rename(source)
            if project_before is not None:
                if project_before_bytes is None:
                    project_before.path.unlink(missing_ok=True)
                else:
                    project_before.path.write_bytes(project_before_bytes)
                self.project = project_before
            if renamed_open_filename is not None:
                self.state.filename = open_filename

        def redo_rename() -> None:
            source.rename(destination)
            for rewrite in reference_rewrites:
                self._replace_asset_bytes(rewrite.path, rewrite.after)
            if project_after is not None:
                if project_after_bytes is None:
                    project_after.path.unlink(missing_ok=True)
                else:
                    project_after.path.write_bytes(project_after_bytes)
                self.project = project_after
            if renamed_open_filename is not None:
                self.state.filename = renamed_open_filename

        self.state.commit_history_change(
            f"Renamed asset to {name}",
            before,
            undo_effect=undo_rename,
            redo_effect=redo_rename,
        )
        if selected_asset is not None:
            try:
                remainder = selected_asset.relative_to(source)
            except ValueError:
                pass
            else:
                self._selected_asset = destination / remainder
        try:
            remainder = selected_directory.relative_to(source)
        except ValueError:
            pass
        else:
            self._selected_asset_directory = destination / remainder
        for cached_path, cached in tuple(self._atlas_textures.items()):
            try:
                remainder = cached_path.relative_to(source)
            except ValueError:
                continue
            del self._atlas_textures[cached_path]
            self._atlas_textures[destination / remainder] = cached
        self._refresh_assets()
        self.state.status = f"Renamed asset to {name}"
        if python_result.ambiguous:
            locations = ", ".join(python_result.ambiguous[:5])
            remaining = len(python_result.ambiguous) - 5
            if remaining > 0:
                locations += f", and {remaining} more"
            self.state.status += (
                "; matching Python string literals require manual review: "
                f"{locations}"
            )
        return destination

    @staticmethod
    def _project_with_moved_script(
        project: ProjectConfig | None,
        source: Path,
        destination: Path,
    ) -> ProjectConfig | None:
        moved = AssetsPanel._moved_script_module(
            project,
            source,
            destination,
        )
        if project is None or moved is None:
            return project
        return project.with_renamed_module(*moved)

    @staticmethod
    def _moved_script_module(
        project: ProjectConfig | None,
        source: Path,
        destination: Path,
    ) -> tuple[str, str] | None:
        if project is None or source.suffix.lower() != ".py":
            return None
        try:
            old_module = project.module_for_path(source)
        except ProjectFormatError:
            return None
        if old_module not in project.script_modules:
            return None
        new_module = project.module_for_path(destination)
        return old_module, new_module

    def _move_assets(
        self,
        paths: tuple[Path, ...],
        directory: Path,
    ) -> tuple[Path, ...]:
        root = self.state.asset_root.resolve()
        directory = directory.resolve()
        directory.relative_to(root)
        if not directory.is_dir():
            raise ValueError("asset move destination must be a folder")

        moves: list[tuple[Path, Path, str, str]] = []
        destinations: set[Path] = set()
        for path in dict.fromkeys(paths):
            source = path.resolve()
            source.relative_to(root)
            if not source.is_file():
                raise ValueError(f"asset is not a file: {source.name}")
            if source.parent == directory:
                continue
            destination = directory / source.name
            if destination.exists() or destination in destinations:
                raise ValueError(
                    f"asset already exists in {directory.name}: "
                    f"{source.name}"
                )
            destinations.add(destination)
            moves.append(
                (
                    source,
                    destination,
                    source.relative_to(root).as_posix(),
                    destination.relative_to(root).as_posix(),
                )
            )
        if not moves:
            return ()

        before = self.state.begin_history_change()
        completed_moves: list[tuple[Path, Path, str, str]] = []
        completed_reference_moves: list[
            tuple[Path, Path, str, str]
        ] = []
        reference_rewrites = []
        ambiguous_python_references: list[str] = []
        project_before = self.project
        project_after = project_before
        module_moves: list[tuple[str, str]] = []
        project_before_bytes = (
            project_before.path.read_bytes()
            if project_before is not None and project_before.path.is_file()
            else None
        )
        if project_after is not None:
            for source, destination, _, _ in moves:
                moved_module = self._moved_script_module(
                    project_after,
                    source,
                    destination,
                )
                if moved_module is not None:
                    module_moves.append(moved_module)
                project_after = self._project_with_moved_script(
                    project_after,
                    source,
                    destination,
                )
        open_filename = (
            self.state.filename.resolve()
            if self.state.filename is not None
            else None
        )
        moved_open_filename = next(
            (
                destination
                for source, destination, _, _ in moves
                if source == open_filename
            ),
            None,
        )
        excluded_paths = (
            (moved_open_filename or open_filename,)
            if moved_open_filename is not None or open_filename is not None
            else ()
        )
        try:
            for source, destination, old_relative, new_relative in moves:
                source.rename(destination)
                completed_moves.append(
                    (source, destination, old_relative, new_relative)
                )
            for source, destination, old_relative, new_relative in moves:
                self.state.rename_asset_references(
                    old_relative,
                    new_relative,
                    record_history=False,
                )
                completed_reference_moves.append(
                    (source, destination, old_relative, new_relative)
                )
                reference_rewrites.extend(
                    rewrite_data_asset_references(
                        root,
                        old_relative,
                        new_relative,
                        excluded_paths=excluded_paths,
                    )
                )
                python_result = rewrite_python_asset_references(
                    root,
                    old_relative,
                    new_relative,
                )
                reference_rewrites.extend(python_result.rewrites)
                ambiguous_python_references.extend(
                    python_result.ambiguous
                )
            for old_module, new_module in module_moves:
                reference_rewrites.extend(
                    rewrite_python_module_references(
                        root,
                        old_module,
                        new_module,
                    )
                )
            if project_after is not None and project_after != project_before:
                project_after.write()
                self.project = project_after
            if moved_open_filename is not None:
                self.state.filename = moved_open_filename
        except Exception:
            for rewrite in reversed(reference_rewrites):
                self._replace_asset_bytes(rewrite.path, rewrite.before)
            for source, destination, old_relative, new_relative in reversed(
                completed_reference_moves
            ):
                self.state.rename_asset_references(
                    new_relative,
                    old_relative,
                    record_history=False,
                )
            for source, destination, _, _ in reversed(completed_moves):
                destination.rename(source)
            if project_before is not None:
                if project_before_bytes is None:
                    project_before.path.unlink(missing_ok=True)
                else:
                    project_before.path.write_bytes(project_before_bytes)
                self.project = project_before
            self.state.filename = open_filename
            raise
        project_after_bytes = (
            project_after.path.read_bytes()
            if project_after is not None and project_after.path.is_file()
            else None
        )

        def undo_move() -> None:
            for rewrite in reversed(reference_rewrites):
                self._replace_asset_bytes(rewrite.path, rewrite.before)
            for source, destination, _, _ in reversed(moves):
                destination.rename(source)
            if project_before is not None:
                if project_before_bytes is None:
                    project_before.path.unlink(missing_ok=True)
                else:
                    project_before.path.write_bytes(project_before_bytes)
                self.project = project_before
            if moved_open_filename is not None:
                self.state.filename = open_filename

        def redo_move() -> None:
            for source, destination, _, _ in moves:
                source.rename(destination)
            for rewrite in reference_rewrites:
                self._replace_asset_bytes(rewrite.path, rewrite.after)
            if project_after is not None:
                if project_after_bytes is None:
                    project_after.path.unlink(missing_ok=True)
                else:
                    project_after.path.write_bytes(project_after_bytes)
                self.project = project_after
            if moved_open_filename is not None:
                self.state.filename = moved_open_filename

        count = len(moves)
        self.state.commit_history_change(
            f"Moved {count} asset{'' if count == 1 else 's'}",
            before,
            undo_effect=undo_move,
            redo_effect=redo_move,
        )
        moved_by_source = {
            source: destination for source, destination, _, _ in moves
        }
        self._selected_assets = {
            moved_by_source.get(path.resolve(), path)
            for path in self._selected_assets
        }
        if self._selected_asset is not None:
            self._selected_asset = moved_by_source.get(
                self._selected_asset.resolve(),
                self._selected_asset,
            )
        if self._asset_selection_anchor is not None:
            self._asset_selection_anchor = moved_by_source.get(
                self._asset_selection_anchor.resolve(),
                self._asset_selection_anchor,
            )
        for source, destination, _, _ in moves:
            cached = self._atlas_textures.pop(source, None)
            if cached is not None:
                self._atlas_textures[destination] = cached
        self._selected_asset_directory = directory
        self._refresh_assets()
        self.state.error = None
        self.state.status = (
            f"Moved {count} asset{'' if count == 1 else 's'} "
            f"to {directory.name}"
        )
        if ambiguous_python_references:
            unique_locations = tuple(
                dict.fromkeys(ambiguous_python_references)
            )
            locations = ", ".join(unique_locations[:5])
            remaining = len(unique_locations) - 5
            if remaining > 0:
                locations += f", and {remaining} more"
            self.state.status += (
                "; matching Python string literals require manual review: "
                f"{locations}"
            )
        return tuple(destination for _, destination, _, _ in moves)

    def _create_asset_file(self, name: str, content: str) -> Path:
        before = self.state.begin_history_change()
        destination = self._unique_asset_destination(
            self._selected_asset_directory / name
        )
        destination.write_text(content, encoding="utf-8")
        self._commit_created_assets(
            (destination,),
            f"Created asset {destination.name}",
            before,
        )
        self._selected_asset = destination
        self._refresh_assets()
        return destination

    def _create_python_script(self, name: str, *, template: str = "Empty Script") -> Path:
        from ..script_templates import script_source
        class_name = name.strip()
        if not class_name.isidentifier() or keyword.iskeyword(class_name):
            raise ValueError(
                "script name must be a valid Python class name, "
                "for example PlayerController"
            )
        filename_stem = re.sub(
            r"([a-z0-9])([A-Z])",
            r"\1_\2",
            re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", class_name),
        ).lower()
        destination = self._selected_asset_directory / (
            f"{filename_stem}.py"
        )
        if destination.exists():
            raise ValueError(
                f"a script named {destination.name} already exists"
            )
        project = self.project or ProjectConfig.create(
            self.state.asset_root
        )
        module = project.module_for_path(destination)
        component_type = f"{module}.{class_name}"
        content = script_source(class_name, component_type, template)
        created = self._create_asset_file(destination.name, content)
        self._register_project_script(created)
        return created

    def _create_asset_scene(self, name: str | None = None) -> Path:
        before = self.state.begin_history_change()
        destination = (
            self._unique_asset_destination(
                self._selected_asset_directory / "New Scene.scene.json"
            )
            if name is None
            else self._new_asset_destination(name, ".scene.json")
        )
        new_scene_document().write(destination)
        self._commit_created_assets(
            (destination,),
            f"Created scene {destination.name}",
            before,
        )
        self._selected_asset = destination
        self._refresh_assets()
        return destination

    def _create_particle_asset(self, name: str | None = None) -> Path:
        before = self.state.begin_history_change()
        destination = (
            self._unique_asset_destination(
                self._selected_asset_directory
                / "New Particle Effect.particle.json"
            )
            if name is None
            else self._new_asset_destination(name, ".particle.json")
        )
        ParticleEffectDefinition().write(destination)
        self._commit_created_assets(
            (destination,),
            f"Created particle effect {destination.name}",
            before,
        )
        self._selected_asset = destination
        self._refresh_assets()
        self._open_particle_asset(destination)
        return destination

    def _draw_create_data_asset_menu(self) -> None:
        try:
            types = DataAssetLibrary(self.state.asset_root).types()
        except DataAssetFormatError as error:
            if imgui.begin_menu("Data Asset", False):
                imgui.text_disabled(str(error))
                imgui.end_menu()
            return
        if not imgui.begin_menu("Data Asset", bool(types)):
            return
        for _, asset_type in types:
            if imgui.menu_item(asset_type.name, "", False)[0]:
                self._begin_create_named_asset(
                    "data_asset",
                    asset_type=asset_type,
                )
        imgui.end_menu()

    def _begin_create_named_asset(
        self,
        kind: str,
        *,
        asset_type: DataAssetType | None = None,
    ) -> None:
        suffix = ""
        if kind == "folder":
            default_name = "New Folder"
        elif kind == "scene":
            default_name = "New Scene"
            suffix = ".scene.json"
        elif kind == "particle":
            default_name = "New Particle Effect"
            suffix = ".particle.json"
        elif kind == "data_asset" and asset_type is not None:
            default_name = f"New {asset_type.name}"
            suffix = DATA_ASSET_SUFFIX
        else:
            raise ValueError(f"unknown named asset kind: {kind}")
        candidate = self._unique_asset_destination(
            self._selected_asset_directory / f"{default_name}{suffix}"
        )
        self._new_asset_kind = kind
        self._new_asset_name = (
            candidate.name.removesuffix(suffix)
            if suffix
            else candidate.name
        )
        self._new_asset_data_type = asset_type
        self._new_asset_focus_pending = True
        self.state.error = None
        self._popup_to_open = "Create Asset"

    def _draw_create_asset_modal(self) -> None:
        opened, _ = imgui.begin_popup_modal(
            "Create Asset",
            None,
            _flag(imgui.WindowFlags_.always_auto_resize),
        )
        if not opened:
            return
        kind = self._new_asset_kind
        labels = {
            "folder": "Folder",
            "scene": "Scene",
            "particle": "Particle Effect",
            "data_asset": (
                self._new_asset_data_type.name
                if self._new_asset_data_type is not None
                else "Data Asset"
            ),
        }
        imgui.text(f"{labels.get(kind, 'Asset')} name")
        if self._new_asset_focus_pending:
            imgui.set_keyboard_focus_here()
            self._new_asset_focus_pending = False
        submitted, self._new_asset_name = imgui.input_text(
            "##new-asset-name",
            self._new_asset_name,
            _flag(imgui.InputTextFlags_.enter_returns_true),
        )
        if imgui.button("Create") or submitted:
            try:
                self._create_named_asset()
            except (DataAssetFormatError, OSError, ValueError) as error:
                self.state.error = str(error)
                self._new_asset_focus_pending = True
            else:
                self.state.error = None
                self._new_asset_kind = None
                self._new_asset_data_type = None
                imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("Cancel"):
            self._new_asset_kind = None
            self._new_asset_data_type = None
            imgui.close_current_popup()
        if self.state.error:
            imgui.text_wrapped(self.state.error)
        imgui.end_popup()

    def _create_named_asset(self) -> Path:
        kind = self._new_asset_kind
        if kind == "folder":
            return self._create_asset_folder(self._new_asset_name)
        if kind == "scene":
            return self._create_asset_scene(self._new_asset_name)
        if kind == "particle":
            return self._create_particle_asset(self._new_asset_name)
        if kind == "data_asset" and self._new_asset_data_type is not None:
            return self._create_data_asset(
                self._new_asset_data_type,
                self._new_asset_name,
            )
        raise ValueError("no asset creation is pending")

    def _new_asset_destination(
        self,
        name: str,
        suffix: str = "",
    ) -> Path:
        normalized = name.strip()
        if (
            not normalized
            or normalized in {".", ".."}
            or Path(normalized).name != normalized
        ):
            raise ValueError("name must be a single non-empty name")
        destination = self._selected_asset_directory / (
            normalized
            if suffix and normalized.endswith(suffix)
            else f"{normalized}{suffix}"
        )
        if destination.exists():
            raise ValueError(f"asset already exists: {destination.name}")
        return destination

    def _begin_create_data_asset_type(self) -> None:
        used_identifiers = {
            asset_type.type_id
            for _, asset_type in DataAssetLibrary(
                self.state.asset_root
            ).types()
        }
        index = 1
        while True:
            name = "DataAsset" if index == 1 else f"DataAsset{index}"
            asset_type = DataAssetType.create(name)
            if asset_type.type_id not in used_identifiers:
                break
            index += 1
        self._new_data_asset_type_name = name
        self._new_data_asset_type_focus_pending = True
        self._popup_to_open = "Create Data Asset Type"

    def _draw_create_data_asset_type_modal(self) -> None:
        opened, _ = imgui.begin_popup_modal(
            "Create Data Asset Type",
            None,
            _flag(imgui.WindowFlags_.always_auto_resize),
        )
        if not opened:
            return
        if self._new_data_asset_type_focus_pending:
            imgui.set_keyboard_focus_here()
            self._new_data_asset_type_focus_pending = False
        submitted, self._new_data_asset_type_name = imgui.input_text(
            "Name",
            self._new_data_asset_type_name,
            _flag(imgui.InputTextFlags_.enter_returns_true),
        )
        if imgui.button("Create") or submitted:
            try:
                self._create_data_asset_type(
                    self._new_data_asset_type_name
                )
            except (DataAssetFormatError, OSError, ValueError) as error:
                self.state.error = str(error)
                self._new_data_asset_type_focus_pending = True
            else:
                self.state.error = None
                imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("Cancel"):
            imgui.close_current_popup()
        if self.state.error:
            imgui.text_wrapped(self.state.error)
        imgui.end_popup()

    def _create_data_asset_type(self, name: str) -> Path:
        asset_type = DataAssetType.create(name.strip())
        existing = DataAssetLibrary(self.state.asset_root).types()
        if any(
            candidate.type_id == asset_type.type_id
            for _, candidate in existing
        ):
            raise ValueError(
                "Data Asset Type identifier already exists: "
                f"{asset_type.type_id}"
            )
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", " ", asset_type.name)
        file_name = safe_name.strip() or "DataAsset"
        destination = (
            self._selected_asset_directory
            / f"{file_name}{DATA_ASSET_TYPE_SUFFIX}"
        )
        if destination.exists():
            raise ValueError(
                f"asset already exists: {destination.name}"
            )
        before = self.state.begin_history_change()
        asset_type.write(destination)
        self._commit_created_assets(
            (destination,),
            f"Created Data Asset Type {destination.name}",
            before,
        )
        self._selected_asset = destination
        self._refresh_assets()
        return destination

    def _create_data_asset(
        self,
        asset_type: DataAssetType,
        name: str | None = None,
    ) -> Path:
        before = self.state.begin_history_change()
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", " ", asset_type.name)
        destination = (
            self._unique_asset_destination(
                self._selected_asset_directory
                / f"New {safe_name.strip() or 'Data Asset'}"
                f"{DATA_ASSET_SUFFIX}"
            )
            if name is None
            else self._new_asset_destination(name, DATA_ASSET_SUFFIX)
        )
        DataAsset.create(asset_type).write(destination)
        self._commit_created_assets(
            (destination,),
            f"Created {asset_type.name} {destination.name}",
            before,
        )
        self._selected_asset = destination
        self._refresh_assets()
        return destination

    def _create_particle_asset_from_preset(
        self,
        preset: str,
    ) -> Path:
        before = self.state.begin_history_change()
        display_name = preset.replace("_", " ").title()
        destination = self._unique_asset_destination(
            self._selected_asset_directory
            / f"{display_name}.particle.json"
        )
        particle_preset(preset).write(destination)
        self._commit_created_assets(
            (destination,),
            f"Created {display_name} particle effect",
            before,
        )
        self._selected_asset = destination
        self._refresh_assets()
        self._open_particle_asset(destination)
        return destination

    def _copy_asset(self, path: Path) -> None:
        path = path.resolve()
        path.relative_to(self.state.asset_root)
        self._asset_clipboard = path
        self.state.status = f"Copied asset {path.name}"
        self.state.error = None

    def _paste_asset(self, directory: Path) -> Path | None:
        source = self._asset_clipboard
        if source is None:
            return None
        if not source.exists():
            raise ValueError(f"copied asset no longer exists: {source.name}")
        directory = directory.resolve()
        directory.relative_to(self.state.asset_root)
        if not directory.is_dir():
            raise ValueError("asset paste destination must be a folder")
        if source.is_dir():
            try:
                directory.relative_to(source)
            except ValueError:
                pass
            else:
                raise ValueError("cannot paste a folder inside itself")
        before = self.state.begin_history_change()
        destination = self._unique_asset_destination(
            directory / source.name
        )
        if source.is_dir():
            shutil.copytree(source, destination)
        else:
            shutil.copy2(source, destination)
            if source.name.endswith(PREFAB_SUFFIX):
                copied_prefab = PrefabDocument.read(destination)
                PrefabDocument.create(
                    copied_prefab.template,
                    kind=copied_prefab.kind,
                ).write(destination)
        self._commit_created_assets(
            (destination,),
            f"Pasted asset {destination.name}",
            before,
        )
        self._selected_asset = (
            destination if destination.is_file() else None
        )
        self._selected_asset_directory = (
            destination if destination.is_dir() else destination.parent
        )
        self._refresh_assets()
        return destination

    def _duplicate_asset(self, path: Path) -> Path:
        self._copy_asset(path)
        duplicated = self._paste_asset(path.parent)
        if duplicated is None:
            raise ValueError("asset could not be duplicated")
        return duplicated

    def _request_delete_asset(self, path: Path) -> None:
        """Delete ``path``, asking first if anything still refers to it."""
        source = path.resolve()
        if source == self.state.asset_root:
            raise ValueError("the asset root cannot be deleted")
        references = find_asset_references(
            self.state.asset_root,
            source,
            document=self.state.document,
            document_path=self.state.filename,
            project=self.project,
        )
        if not references:
            self._delete_asset(source)
            return
        self._pending_asset_delete = (source, references)
        self._popup_to_open = "Delete Referenced Asset"

    def _confirm_pending_asset_delete(self) -> None:
        pending = self._pending_asset_delete
        self._pending_asset_delete = None
        if pending is None:
            return
        source, _ = pending
        if not source.exists():
            return
        project = self.project
        if project is not None:
            for module in project.script_modules:
                base = project.root.joinpath(*module.split("."))
                script = next(
                    (
                        candidate
                        for candidate in (
                            base.with_suffix(".py"),
                            base / "__init__.py",
                        )
                        if candidate.exists()
                        and candidate.resolve().is_relative_to(source)
                    ),
                    None,
                )
                if script is not None:
                    self._unregister_project_script(script)
        self._delete_asset(source)
        self.preview.reload()

    def _delete_asset(self, path: Path) -> None:
        source = path.resolve()
        source.relative_to(self.state.asset_root)
        if source == self.state.asset_root:
            raise ValueError("the asset root cannot be deleted")
        before = self.state.begin_history_change()
        trash = self._unique_asset_destination(
            self._asset_trash_root / source.name
        )
        source.rename(trash)

        def undo_delete() -> None:
            trash.rename(source)

        def redo_delete() -> None:
            source.rename(trash)

        self.state.commit_history_change(
            f"Deleted asset {source.name}",
            before,
            undo_effect=undo_delete,
            redo_effect=redo_delete,
        )
        self._selected_asset = None
        self._selected_asset_directory = (
            source.parent
            if source.parent.is_dir()
            else self.state.asset_root
        )
        self._refresh_assets()

    def _commit_created_assets(
        self,
        paths: tuple[Path, ...],
        label: str,
        before: EditorSnapshot,
    ) -> None:
        trash_paths = tuple(
            self._unique_asset_destination(
                self._asset_trash_root / path.name
            )
            for path in paths
        )

        def undo() -> None:
            for path, trash in zip(paths, trash_paths, strict=True):
                path.rename(trash)

        def redo() -> None:
            for path, trash in zip(paths, trash_paths, strict=True):
                trash.rename(path)

        self.state.commit_history_change(
            label,
            before,
            undo_effect=undo,
            redo_effect=redo,
        )

    def _open_asset(self, path: Path) -> None:
        if self._is_scene_asset(path):
            self._load_scene_asset(path)
            return
        if self._is_particle_asset(path):
            self._open_particle_asset(path)
            return
        if path.is_file() and path.suffix.lower() == ".py":
            try:
                opened = open_file_in_editor(path)
            except ValueError as error:
                self.state.error = str(error)
            else:
                self.state.status = f"Opened {opened.name} in VS Code"
                self.state.error = None
            return
        self._reveal_asset(path)

    @staticmethod
    def _is_scene_asset(path: Path) -> bool:
        return path.is_file() and path.name.lower().endswith(".scene.json")

    @staticmethod
    def _is_particle_asset(path: Path) -> bool:
        return (
            path.is_file()
            and path.name.lower().endswith(".particle.json")
        )

    def _load_scene_asset(self, path: Path) -> None:
        self._path_buffer = str(path)
        self._request_action("open_selected")

    @staticmethod
    def _reveal_asset(path: Path) -> None:
        system = platform.system()
        if system == "Darwin":
            subprocess.Popen(["open", "-R", str(path)])
        elif system == "Windows":
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent)])

    def _asset_matches_kind(self, path: Path, kind: str) -> bool:
        if kind == "asset":
            return path.is_file()
        if kind.startswith("data_asset"):
            if not path.name.endswith(DATA_ASSET_SUFFIX):
                return False
            expected = kind.partition(":")[2]
            if not expected:
                return True
            try:
                return DataAsset.read(path).type_id == expected
            except DataAssetFormatError:
                return False
        if kind == "image":
            return path.suffix.lower() in _IMAGE_SUFFIXES
        if kind == "animation":
            return path.suffix.lower() == ".gif"
        if kind == "sound":
            return path.suffix.lower() in {
                ".wav",
                ".mp3",
                ".ogg",
                ".flac",
            }
        if kind == "particle":
            return path.name.lower().endswith(".particle.json")
        if kind == "font":
            return path.suffix.lower() in {".ttf", ".otf"}
        return False

    def _draw_asset_reference_field(
        self,
        label: str,
        current: str,
        field_id: str,
        *,
        kind: str,
    ) -> None:
        target = _AssetPickerTarget(field_id, label, kind, current)
        active = (
            self._asset_picker is not None
            and self._asset_picker.field_id == field_id
        )
        result = AssetField(
            label,
            field_id,
            active=active,
            payload_type=_ASSET_DRAG_PAYLOAD,
            kind=kind,
            clearable=self._asset_field_clearable(field_id),
            missing=(
                bool(current)
                and not (self.state.asset_root / current).exists()
            ),
        ).draw_asset(current)
        self._asset_field_button_rects[field_id] = (
            *result.button_minimum,
            *result.button_maximum,
        )
        self._asset_field_targets[field_id] = target
        if result.cleared:
            try:
                self._clear_asset(target)
            except (ValueError, SceneFormatError) as error:
                self.state.error = str(error)
            return
        if result.dropped and self._asset_drag_path is not None:
            try:
                self._assign_asset(target, self._asset_drag_path)
                self._asset_picker = None
            except (ValueError, SceneFormatError) as error:
                self.state.error = str(error)

    @staticmethod
    def _asset_field_clearable(field_id: str) -> bool:
        return field_id.startswith((
            "sprite-image:", "background-image:",
            "sprite-animation-state:", "sprite-animation-frame:",
            "particle-effect:",
            "particle-image:",
            "font:",
            "gui-font:",
            "gui-image:",
            "property-asset:",
        ))

    def _clear_asset(self, target: _AssetPickerTarget) -> None:
        if not self._asset_field_clearable(target.field_id):
            raise ValueError(f"{target.label.title()} cannot be empty")
        if target.field_id.startswith(("sprite-animation-state:", "sprite-animation-frame:")):
            _, component, state, frame = target.field_id.split(":")
            self.state.set_sprite_animation_frame_image(int(component), int(state), int(frame), None)
        elif target.field_id.startswith("background-image:"):
            self.state.clear_selected_background_image(component_index=int(target.field_id.split(":")[1]))
        elif target.field_id.startswith("particle-effect:"):
            self.state.set_component_value(
                int(target.field_id.split(":")[1]),
                "effect",
                "",
            )
        elif target.field_id.startswith("particle-image:"):
            self._set_particle_image(None)
        elif target.field_id.startswith("font:"):
            self.state.set_component_value(
                int(target.field_id.split(":")[1]),
                "font",
                None,
            )
        elif target.field_id.startswith("gui-font:"):
            self.state.set_gui_element_value("font", None)
        elif target.field_id.startswith("gui-image:"):
            self.state.set_gui_element_value("image", None)
        elif target.field_id.startswith("property-asset:"):
            self._pending_asset_values[target.field_id] = ""
        else:
            self.state.clear_selected_sprite_image()
        self._json_buffers[target.field_id] = ""
        if self._asset_picker == target:
            self._asset_picker = None

    def _toggle_asset_picker(
        self,
        target: _AssetPickerTarget,
    ) -> None:
        active = (
            self._asset_picker is not None
            and self._asset_picker.field_id == target.field_id
        )
        self._asset_picker_keep_alive = True
        if active:
            self._asset_picker = None
            self._asset_picker_candidate = None
            return
        self._asset_picker = target
        candidate = (
            (self.state.asset_root / target.current).resolve()
            if target.current
            else None
        )
        if (
            candidate is None
            or not candidate.is_file()
            or not self._asset_matches_kind(candidate, target.kind)
        ):
            candidate = None
        self._asset_picker_candidate = candidate
        self._asset_picker_directory = (
            candidate.parent
            if candidate is not None
            else self._asset_browser_directory
            if self._asset_browser_directory.is_dir()
            else self.state.asset_root
        )
        self._asset_picker_back.clear()
        self._asset_picker_search = ""
        self._popup_to_open = "Select Asset"

    def _draw_asset_picker_modal(self) -> None:
        imgui.set_next_window_size(
            imgui.ImVec2(720, 520),
            _flag(imgui.Cond_.appearing),
        )
        opened, _ = imgui.begin_popup_modal(
            "Select Asset",
            None,
        )
        if not opened:
            return
        target = self._asset_picker
        if target is None:
            imgui.close_current_popup()
            imgui.end_popup()
            return
        self._asset_picker_keep_alive = True
        imgui.text(f"Select {target.label}")
        self._asset_picker_search = self._draw_asset_search_box(
            self._asset_picker_search,
            "asset-picker-search",
            imgui.get_content_region_avail().x,
        )
        directory = self._asset_picker_directory
        root = self.state.asset_root
        if not directory.is_dir() or not directory.is_relative_to(root):
            directory = root
            self._asset_picker_directory = root
            self._asset_picker_back.clear()
        imgui.begin_disabled(not self._asset_picker_back)
        if icon_button(
            icons_fontawesome_6.ICON_FA_ARROW_LEFT,
            "asset-picker-back",
            "Back",
        ):
            self._navigate_asset_picker_back()
            directory = self._asset_picker_directory
        imgui.end_disabled()
        imgui.same_line()
        imgui.begin_disabled(directory == root)
        if icon_button(
            icons_fontawesome_6.ICON_FA_ARROW_UP,
            "asset-picker-up",
            "Up one folder",
        ):
            self._navigate_asset_picker_directory(directory.parent)
            directory = self._asset_picker_directory
        imgui.end_disabled()
        imgui.same_line()
        self._draw_asset_breadcrumbs(
            directory,
            imgui.get_content_region_avail().x,
            picker=True,
        )
        imgui.separator()

        available = imgui.get_content_region_avail()
        footer_height = imgui.get_frame_height_with_spacing()
        content_height = max(80.0, available.y - footer_height)
        preview_width = min(
            260.0,
            max(180.0, available.x * 0.38),
        )
        browser_width = max(
            160.0,
            available.x
            - preview_width
            - imgui.get_style().item_spacing.x,
        )
        confirm = False
        if imgui.begin_child(
            "##asset-picker-browser",
            imgui.ImVec2(browser_width, content_height),
        ):
            confirm = self._draw_asset_picker_contents(target)
        imgui.end_child()
        imgui.same_line()
        if imgui.begin_child(
            "##asset-picker-preview",
            imgui.ImVec2(0, content_height),
            _flag(imgui.ChildFlags_.borders),
        ):
            self._draw_asset_path_preview(
                self._asset_picker_candidate
            )
        imgui.end_child()

        candidate = self._asset_picker_candidate
        imgui.begin_disabled(candidate is None)
        if imgui.button("Select") or confirm:
            assert candidate is not None
            try:
                self._assign_asset_picker(candidate)
            except (ValueError, SceneFormatError) as error:
                self.state.error = str(error)
            else:
                self.state.error = None
                imgui.close_current_popup()
        imgui.end_disabled()
        imgui.same_line()
        if imgui.button("Cancel"):
            self._asset_picker = None
            self._asset_picker_candidate = None
            imgui.close_current_popup()
        if self.state.error:
            imgui.text_wrapped(self.state.error)
        imgui.end_popup()

    def _draw_asset_picker_contents(
        self,
        target: _AssetPickerTarget,
    ) -> bool:
        query = self._asset_picker_search.strip()
        directory = self._asset_picker_directory
        if not query:
            for child in self._asset_directories:
                if child.parent != directory:
                    continue
                _, double_clicked, _, _ = (
                    self._draw_asset_folder_row(
                        child,
                        False,
                        "asset-picker-dir",
                    )
                )
                if double_clicked:
                    self._navigate_asset_picker_directory(child)
            files = tuple(
                path
                for path in self._asset_files
                if path.parent == directory
            )
        else:
            files = tuple(
                path
                for path in self._asset_files
                if self._asset_matches_search(
                    path,
                    query,
                    self.state.asset_root,
                )
            )
            imgui.text_disabled(
                f"{len(files)} result"
                f"{'' if len(files) == 1 else 's'}"
            )
        confirm = False
        compatible_count = 0
        for path in files:
            if not self._asset_matches_kind(path, target.kind):
                continue
            compatible_count += 1
            label = (
                path.relative_to(
                    self.state.asset_root
                ).as_posix()
                if query
                else path.name
            )
            clicked, _ = imgui.selectable(
                f"{self._asset_icon(path)}  {label}"
                f"##asset-picker-file-{path}",
                path == self._asset_picker_candidate,
                _flag(imgui.SelectableFlags_.allow_double_click),
            )
            double_clicked = self._asset_row_double_clicked()
            if clicked:
                self._asset_picker_candidate = path
            if double_clicked:
                self._asset_picker_candidate = path
                confirm = True
        if compatible_count == 0:
            imgui.text_disabled("No compatible assets")
        return confirm

    def _navigate_asset_picker_directory(
        self,
        directory: Path,
    ) -> None:
        directory = directory.resolve()
        directory.relative_to(self.state.asset_root)
        if not directory.is_dir():
            raise ValueError("asset picker destination must be a folder")
        if directory == self._asset_picker_directory:
            return
        self._asset_picker_back.append(
            self._asset_picker_directory
        )
        self._asset_picker_directory = directory
        self._asset_picker_search = ""

    def _navigate_asset_picker_back(self) -> None:
        while self._asset_picker_back:
            directory = self._asset_picker_back.pop()
            if directory.is_dir():
                self._asset_picker_directory = directory
                self._asset_picker_search = ""
                return

    @staticmethod
    def _abbreviate_asset_path(path: str, limit: int = 42) -> str:
        return AssetField.abbreviate_path(path, limit)

    def _assign_asset_picker(self, path: Path) -> None:
        target = self._asset_picker
        if target is None:
            return
        self._assign_asset(target, path)
        self._asset_picker = None
        self._asset_picker_candidate = None

    def _assign_asset(
        self,
        target: _AssetPickerTarget,
        path: Path,
    ) -> None:
        if not self._asset_matches_kind(path, target.kind):
            raise ValueError(
                f"{target.label.title()} requires an asset of type "
                f"{target.kind}"
            )
        relative = path.resolve().relative_to(
            self.state.asset_root
        ).as_posix()
        if target.kind == "font":
            Font(path, presentation_enabled=False)
        if target.field_id.startswith("sprite-image:"):
            self.state.set_selected_sprite_image(path)
        elif target.field_id.startswith("background-image:"):
            self.state.set_selected_background_image(path, component_index=int(target.field_id.split(":")[1]))
        elif target.field_id.startswith(("sprite-animation-frame:", "sprite-animation-state:")):
            parts = target.field_id.split(":")
            if len(parts) != 4:
                raise ValueError(
                    "invalid sprite animation frame target"
                )
            self.state.set_sprite_animation_frame_image(
                int(parts[1]),
                int(parts[2]),
                int(parts[3]),
                path,
            )
        elif target.field_id.startswith("particle-effect:"):
            component_index = int(target.field_id.split(":")[1])
            self.state.set_component_value(
                component_index,
                "effect",
                relative,
            )
            self._open_particle_asset(path)
        elif target.field_id.startswith("particle-image:"):
            self._set_particle_image(relative)
        elif target.field_id.startswith("font:"):
            self.state.set_component_value(
                int(target.field_id.split(":")[1]),
                "font",
                relative,
            )
        elif target.field_id.startswith("gui-font:"):
            self.state.set_gui_element_value("font", relative)
        elif target.field_id.startswith("gui-image:"):
            self.state.set_gui_element_value("image", relative)
        elif target.field_id.startswith("property-asset:"):
            self._pending_asset_values[target.field_id] = relative
        elif target.field_id.startswith("tileset-path:"):
            self._json_buffers[target.field_id] = relative
        elif target.field_id == "image-collection-new":
            self.state.add_image_tileset(relative)
            self.preview.reload()
        elif target.field_id.startswith("image-collection-add:"):
            identifier = target.field_id.removeprefix(
                "image-collection-add:"
            )
            self.state.add_image_tile(
                relative,
                tileset_identifier=identifier,
            )
            self.preview.reload()
        else:
            raise ValueError("unknown asset field")
        self.state.error = None
        self.state.status = f"Selected asset {relative}"

    def _import_external_assets(
        self,
        paths: list[str] | tuple[str, ...],
    ) -> tuple[Path, ...]:
        before = self.state.begin_history_change()
        destination_directory = self._selected_asset_directory.resolve()
        destination_directory.relative_to(self.state.asset_root)
        imported: list[Path] = []
        for raw_path in paths:
            source = Path(raw_path).expanduser().resolve()
            if not source.exists():
                raise ValueError(f"dropped asset does not exist: {source}")
            try:
                source.relative_to(self.state.asset_root)
            except ValueError:
                pass
            else:
                self._selected_asset = source if source.is_file() else None
                continue
            destination = self._unique_asset_destination(
                destination_directory / source.name
            )
            if source.is_dir():
                shutil.copytree(source, destination)
            elif source.is_file():
                shutil.copy2(source, destination)
            else:
                raise ValueError(
                    f"unsupported dropped asset: {source}"
                )
            imported.append(destination)
        self._refresh_assets()
        if imported:
            self._commit_created_assets(
                tuple(imported),
                (
                    f"Imported {len(imported)} asset"
                    f"{'' if len(imported) == 1 else 's'}"
                ),
                before,
            )
            last = imported[-1]
            self._selected_asset = last if last.is_file() else None
            self.state.status = (
                f"Imported {len(imported)} asset"
                f"{'' if len(imported) == 1 else 's'}"
            )
            for imported_path in imported:
                scripts = (
                    (imported_path,)
                    if imported_path.is_file()
                    and imported_path.suffix.lower() == ".py"
                    else tuple(imported_path.rglob("*.py"))
                    if imported_path.is_dir()
                    else ()
                )
                for script in scripts:
                    self._register_project_script(script)
        return tuple(imported)

    @staticmethod
    def _unique_asset_destination(destination: Path) -> Path:
        if not destination.exists():
            return destination
        stem = destination.stem
        suffix = destination.suffix
        index = 2
        while True:
            candidate = destination.with_name(
                f"{stem} {index}{suffix}"
            )
            if not candidate.exists():
                return candidate
            index += 1

    def _add_empty_sprite(self) -> None:
        try:
            self.state.add_sprite()
        except ValueError as error:
            self.state.error = str(error)

    def _add_sprite_from_selected_asset(self) -> None:
        selected = self._selected_asset
        if (
            selected is None
            or selected.suffix.lower() not in _IMAGE_SUFFIXES
        ):
            self.state.error = (
                "Select a PNG, JPG, JPEG, or BMP image in Assets first"
            )
            return
        try:
            self.state.add_sprite(selected)
        except (ValueError, OSError) as error:
            self.state.error = str(error)
