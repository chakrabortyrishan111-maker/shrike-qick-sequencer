(* top *)
module main (
    (* iopad_external_pin, clkbuf_inhibit *) input  wire clk,              // Internal 50 MHz Oscillator
    (* iopad_external_pin *)                 output wire osc_en,           // Enables internal oscillator
    (* iopad_external_pin *)                 input  wire spi_sck,          // [PIN 3]  <- RP2040 GPIO2
    (* iopad_external_pin *)                 input  wire spi_mosi,         // [PIN 5]  <- RP2040 GPIO3
    (* iopad_external_pin *)                 input  wire spi_cs_n,         // [PIN 4]  <- RP2040 GPIO1
    (* iopad_external_pin *)                 input  wire qubit_state,      // [PIN 18] <- RP2040 GPIO14
    (* iopad_external_pin *)                 output reg  pulse_active,     // [PIN 6]  -> RP2040 GPIO0
    (* iopad_external_pin *)                 output wire pulse_active_oe,  // [PIN 6]  Output Enable
    (* iopad_external_pin *)                 output wire pulse_dac_msb,    // [PIN 17] -> RP2040 GPIO15
    (* iopad_external_pin *)                 output wire pulse_dac_msb_oe  // [PIN 17] Output Enable
);

    assign osc_en           = 1'b1;
    assign pulse_active_oe  = 1'b1;
    assign pulse_dac_msb_oe = 1'b1;

    // =========================================================================
    // 1. CLOCK DOMAIN CROSSING (2-FF Synchronizers for RP2040 -> FPGA signals)
    // =========================================================================
    reg [2:0] sck_sync  = 3'b000;
    reg [1:0] mosi_sync = 2'b00;
    reg [1:0] cs_sync   = 2'b11;
    reg [1:0] q_sync    = 2'b00;

    always @(posedge clk) begin
        sck_sync  <= {sck_sync[1:0], spi_sck};
        mosi_sync <= {mosi_sync[0], spi_mosi};
        cs_sync   <= {cs_sync[0], spi_cs_n};
        q_sync    <= {q_sync[0], qubit_state};
    end

    wire sck_rising = (sck_sync[2:1] == 2'b01);
    wire cs_active  = (cs_sync[1] == 1'b0);
    wire q_state_s  = q_sync[1];

    // =========================================================================
    // 2. SPI SLAVE LOADER (Receives 16-bit instructions)
    // =========================================================================
    reg [15:0] spi_shift = 16'd0;
    reg [3:0]  bit_cnt   = 4'd0;
    reg [15:0] imem [0:15];
    reg [3:0]  wr_ptr    = 4'd0;
    reg        run_en    = 1'b0;
    reg        start_stb = 1'b0;

    always @(posedge clk) begin
        start_stb <= 1'b0;
        if (!cs_active) begin
            bit_cnt <= 4'd0;
        end else if (sck_rising) begin
            spi_shift <= {spi_shift[14:0], mosi_sync[1]};
            if (bit_cnt == 4'd15) begin
                bit_cnt <= 4'd0;
                if ({spi_shift[14:0], mosi_sync[1]} == 16'hE000) begin
                    wr_ptr <= 4'd0;
                    run_en <= 1'b0;
                end else if ({spi_shift[14:0], mosi_sync[1]} == 16'hF000) begin
                    run_en    <= 1'b1;
                    start_stb <= 1'b1;
                end else begin
                    imem[wr_ptr] <= {spi_shift[14:0], mosi_sync[1]};
                    wr_ptr       <= wr_ptr + 4'd1;
                end
            end else begin
                bit_cnt <= bit_cnt + 4'd1;
            end
        end
    end

    // =========================================================================
    // 3. 16-SAMPLE GAUSSIAN ENVELOPE LUT (4-bit amplitude)
    // =========================================================================
    reg [3:0] env_idx = 4'd0;
    reg [3:0] gauss_val;
    always @(*) begin
        case (env_idx)
            4'd0:  gauss_val = 4'd1;
            4'd1:  gauss_val = 4'd2;
            4'd2:  gauss_val = 4'd4;
            4'd3:  gauss_val = 4'd7;
            4'd4:  gauss_val = 4'd10;
            4'd5:  gauss_val = 4'd13;
            4'd6:  gauss_val = 4'd15;
            4'd7:  gauss_val = 4'd15;
            4'd8:  gauss_val = 4'd15;
            4'd9:  gauss_val = 4'd15;
            4'd10: gauss_val = 4'd13;
            4'd11: gauss_val = 4'd10;
            4'd12: gauss_val = 4'd7;
            4'd13: gauss_val = 4'd4;
            4'd14: gauss_val = 4'd2;
            4'd15: gauss_val = 4'd1;
        endcase
    end

    // =========================================================================
    // 4. DETERMINISTIC PULSE SEQUENCER FSM
    // =========================================================================
    localparam S_IDLE = 2'd0, S_FETCH = 2'd1, S_WAIT = 2'd2, S_PLAY = 2'd3;

    reg [1:0]  state     = S_IDLE;
    reg [3:0]  pc        = 4'd0;
    reg [13:0] wait_cnt  = 14'd0;
    reg [9:0]  loop_cnt  = 10'd0;
    reg        loop_init = 1'b0;
    reg [3:0]  dac_out   = 4'd0;

    wire [15:0] instr  = imem[pc];
    wire [1:0]  opcode = instr[15:14];
    wire [13:0] arg    = instr[13:0];

    assign pulse_dac_msb = dac_out[3];

    always @(posedge clk) begin
        if (!run_en) begin
            state        <= S_IDLE;
            pc           <= 4'd0;
            env_idx      <= 4'd0;
            pulse_active <= 1'b0;
            dac_out      <= 4'd0;
            loop_init    <= 1'b0;
        end else if (start_stb) begin
            state        <= S_FETCH;
            pc           <= 4'd0;
            env_idx      <= 4'd0;
            pulse_active <= 1'b0;
            dac_out      <= 4'd0;
            loop_init    <= 1'b0;
        end else begin
            case (state)
                S_IDLE: begin
                    env_idx      <= 4'd0;
                    pulse_active <= 1'b0;
                    dac_out      <= 4'd0;
                end

                S_FETCH: begin
                    env_idx      <= 4'd0;
                    pulse_active <= 1'b0;
                    dac_out      <= 4'd0;
                    case (opcode)
                        2'b00: begin
                            if (arg == 14'd0) begin
                                state <= S_IDLE;
                            end else begin
                                wait_cnt <= arg - 14'd1;
                                state    <= S_WAIT;
                            end
                        end
                        2'b01: begin
                            env_idx      <= 4'd1;
                            pulse_active <= 1'b1;
                            dac_out      <= gauss_val;
                            state        <= S_PLAY;
                        end
                        2'b10: begin
                            if (!loop_init) begin
                                loop_cnt  <= arg[13:4];
                                loop_init <= 1'b1;
                                pc        <= arg[3:0];
                            end else if (loop_cnt > 10'd1) begin
                                loop_cnt  <= loop_cnt - 10'd1;
                                pc        <= arg[3:0];
                            end else begin
                                loop_init <= 1'b0;
                                pc        <= pc + 4'd1;
                            end
                        end
                        2'b11: begin
                            if (q_state_s) begin
                                env_idx      <= 4'd1;
                                pulse_active <= 1'b1;
                                dac_out      <= gauss_val;
                                state        <= S_PLAY;
                            end else begin
                                pc <= pc + 4'd1;
                            end
                        end
                    endcase
                end

                S_WAIT: begin
                    if (wait_cnt == 14'd0) begin
                        pc    <= pc + 4'd1;
                        state <= S_FETCH;
                    end else begin
                        wait_cnt <= wait_cnt - 14'd1;
                    end
                end

                S_PLAY: begin
                    pulse_active <= 1'b1;
                    dac_out      <= gauss_val;
                    if (env_idx == 4'd15) begin
                        env_idx <= 4'd0;
                        pc      <= pc + 4'd1;
                        state   <= S_FETCH;
                    end else begin
                        env_idx <= env_idx + 4'd1;
                    end
                end
            endcase
        end
    end
endmodule