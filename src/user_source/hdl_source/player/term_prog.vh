// 自动生成, 请勿手改: python/gen_term_rom.py
localparam [11:0] P_STATUS = 2432, P_LOG = 2635, P_CMDCLR = 2652, P_CMDW = 2658;
localparam [3:0] NCMD = 10;
localparam FONT_DEPTH = 7936;
localparam [5:0] LOG_TOP = 12, LOG_N = 15, CMD_ROW = 29;
localparam [6:0] CMD_C0 = 18, CMD_MAX = 126;
localparam NEV = 18;
localparam [4:0] E_BOOT = 0;
localparam [4:0] E_ST = 1;
localparam [4:0] E_IMG = 2;
localparam [4:0] E_MENU = 3;
localparam [4:0] E_PMODE = 4;
localparam [4:0] E_ARM = 5;
localparam [4:0] E_ALM = 6;
localparam [4:0] E_WAVE = 7;
localparam [4:0] E_AUTO = 8;
localparam [4:0] E_EFF = 9;
localparam [4:0] E_AMODE = 10;
localparam [4:0] E_WAV = 11;
localparam [4:0] E_BAD = 12;
localparam [4:0] E_CMD = 13;
localparam [4:0] E_CMDERR = 14;
localparam [4:0] E_SLEEP = 15;
localparam [4:0] E_SET = 16;
localparam [4:0] E_WDT = 17;
// 事件表: {按值选消息, 有后缀, 后缀 STR 数据字[8:0], 消息 STR 数据字[8:0]}  (数据字 = {sz[1:0], 槽号[6:0]})
function [19:0] ev_tab;
    input [4:0] e;
    begin
        case (e)
            5'd0: ev_tab = {1'b0, 1'b0, 9'h000, 9'h0c6};  // BOOT
            5'd1: ev_tab = {1'b1, 1'b0, 9'h000, 9'h0b7};  // ST
            5'd2: ev_tab = {1'b0, 1'b0, 9'h000, 9'h0a9};  // IMG
            5'd3: ev_tab = {1'b0, 1'b1, 9'h000, 9'h0ae};  // MENU
            5'd4: ev_tab = {1'b0, 1'b1, 9'h00b, 9'h0aa};  // PMODE
            5'd5: ev_tab = {1'b1, 1'b0, 9'h000, 9'h0af};  // ARM
            5'd6: ev_tab = {1'b1, 1'b0, 9'h000, 9'h0bd};  // ALM
            5'd7: ev_tab = {1'b0, 1'b1, 9'h000, 9'h0b1};  // WAVE
            5'd8: ev_tab = {1'b0, 1'b1, 9'h000, 9'h0ab};  // AUTO
            5'd9: ev_tab = {1'b0, 1'b1, 9'h024, 9'h0ac};  // EFF
            5'd10: ev_tab = {1'b0, 1'b1, 9'h02d, 9'h050};  // AMODE
            5'd11: ev_tab = {1'b0, 1'b0, 9'h000, 9'h0ad};  // WAV
            5'd12: ev_tab = {1'b0, 1'b0, 9'h000, 9'h0c1};  // BAD
            5'd13: ev_tab = {1'b0, 1'b1, 9'h044, 9'h04f};  // CMD
            5'd14: ev_tab = {1'b1, 1'b0, 9'h000, 9'h0b2};  // CMDERR
            5'd15: ev_tab = {1'b1, 1'b0, 9'h000, 9'h0c7};  // SLEEP
            5'd16: ev_tab = {1'b1, 1'b0, 9'h000, 9'h0c2};  // SET
            5'd17: ev_tab = {1'b0, 1'b0, 9'h000, 9'h0cb};  // WDT
            default: ev_tab = 20'h0;
        endcase
    end
endfunction
// 调色板
function [23:0] pal;
    input [2:0] k;
    begin
        case (k)
            3'd0: pal = 24'h4A5868;
            3'd1: pal = 24'hE6EDF3;
            3'd2: pal = 24'h4DD0E1;
            3'd3: pal = 24'h69F0AE;
            3'd4: pal = 24'hFFD740;
            3'd5: pal = 24'hFF5252;
            3'd6: pal = 24'h9AA8B6;
            3'd7: pal = 24'h82B1FF;
        endcase
    end
endfunction
localparam [23:0] BG_MAIN = 24'h0B1622, BG_TITLE = 24'h0D47A1, BG_SBAR = 24'h1C2833, CURSOR = 24'hE6EDF3;
