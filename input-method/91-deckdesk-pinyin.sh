# DeckDesk Pinyin v1
# Only sourced by the KDE desktop session.
if [ -n "${WAYLAND_DISPLAY:-}" ] || [ "${XDG_SESSION_TYPE:-}" = wayland ]; then
  unset QT_IM_MODULE QT_IM_MODULES GTK_IM_MODULE SDL_IM_MODULE IBUS_ADDRESS IBUS_ADDRESS_FILE
  export XMODIFIERS=@im=fcitx
  export QT_IM_MODULES="wayland;fcitx;ibus"
fi
